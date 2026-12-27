"""flutter-qa command line (Typer)."""

import json
import sys
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from flutter_qa import __version__
from flutter_qa.config.loader import ConfigError, LoadedConfig, config_from_cli, load_config
from flutter_qa.config.schema import json_schema
from flutter_qa.devices.adb import AdbClient, find_sdk, require_tool, sdk_tool
from flutter_qa.devices.android import (
    AndroidController,
    boot_avd,
    list_avds,
    resolve_target,
    running_emulators,
    shutdown_self_booted,
)
from flutter_qa.devices.base import DeviceError, NotSelfBooted
from flutter_qa.doctor import checks as doctor_checks
from flutter_qa.doctor.report import render as render_doctor
from flutter_qa.doctor.report import to_json as doctor_json
from flutter_qa.engines.smoke import SmokeEngine
from flutter_qa.report.models import EXIT_CODES, Status, TestCase
from flutter_qa.run.artifacts import (
    ArtifactStore,
    SelfBootRegistry,
    clean_runs,
    latest_run_dir,
    make_run_id,
    parse_duration,
)
from flutter_qa.run.context import Action, RunContext
from flutter_qa.run.runner import execute
from flutter_qa.util import proc, redact
from flutter_qa.util.proc import ProcError

DEFAULT_OUT = ".flutter-qa/runs"

app = typer.Typer(help="Flutter AI QA Agent (Phase 1: Android smoke runs).", no_args_is_help=True)
device_app = typer.Typer(help="List, boot and shut down devices.", no_args_is_help=True)
app_app = typer.Typer(help="Install and launch the app under test.", no_args_is_help=True)
capture_app = typer.Typer(help="Capture screenshots and logs.", no_args_is_help=True)
config_app = typer.Typer(help="Validate configs and print the schema.", no_args_is_help=True)
app.add_typer(device_app, name="device")
app.add_typer(app_app, name="app")
app.add_typer(capture_app, name="capture")
app.add_typer(config_app, name="config")

console = Console()
err = Console(stderr=True)

OutDir = Annotated[Path, typer.Option("--out-dir", help="Run directory root.")]
DeviceOpt = Annotated[str | None, typer.Option("--device", help="adb serial (default: the only device).")]


def _fail(msg: str, code: int = 1) -> typer.Exit:
    err.print(f"[bold red]error:[/] {redact.redact(msg)}")
    return typer.Exit(code)


def _registry(out_dir: Path) -> SelfBootRegistry:
    return SelfBootRegistry(out_dir)


def _serial(device: str | None, out_dir: Path) -> str:
    serial, reason = resolve_target(device or "auto", AdbClient(None), _registry(out_dir))
    if serial is None:
        raise _fail(reason or "no device", 2)
    return serial


def apk_package(apk: Path) -> str | None:
    """Package name inside an APK via build-tools aapt2, or None if aapt2 is unavailable."""
    sdk = find_sdk()
    tool = sdk_tool(sdk.path, "aapt2") if sdk else None
    if tool is None:
        return None
    try:
        res = proc.run([str(tool), "dump", "packagename", str(apk)], timeout_s=60)
    except ProcError:
        return None
    name = res.stdout.strip().splitlines()[-1].strip() if res.ok and res.stdout.strip() else ""
    return name or None


@app.callback(invoke_without_command=True)
def _main(
    version: Annotated[bool, typer.Option("--version", help="Print the version.")] = False,
) -> None:
    if version:
        console.print(f"flutter-qa {__version__}")
        raise typer.Exit(0)


# --- doctor -----------------------------------------------------------------------------------
@app.command()
def doctor(json_out: Annotated[bool, typer.Option("--json", help="JSON output.")] = False) -> None:
    """Check the machine. Exit 0 only if the Android Phase 1 requirements pass."""
    checks = doctor_checks.run_all()
    if json_out:
        typer.echo(doctor_json(checks))
    else:
        render_doctor(checks, console)
    raise typer.Exit(doctor_checks.exit_code(checks))


# --- device -----------------------------------------------------------------------------------
@device_app.command("list")
def device_list(out_dir: OutDir = Path(DEFAULT_OUT)) -> None:
    """adb devices, AVDs, and booted iOS simulators (list only)."""
    reg = _registry(out_dir)
    adb = AdbClient(None)
    try:
        devices = adb.devices()
    except ProcError as exc:
        raise _fail(str(exc)) from exc
    names = running_emulators(adb)
    t = Table(title="Android devices (adb)")
    for col in ("serial", "state", "avd", "booted by flutter-qa"):
        t.add_column(col)
    for serial, state in devices:
        t.add_row(serial, state, names.get(serial) or "-", "yes" if reg.get(serial) else "no")
    if not devices:
        t.add_row("(none)", "", "", "")
    console.print(t)
    try:
        avds = list_avds()
    except ProcError as exc:
        avds = []
        err.print(f"[yellow]could not list AVDs:[/] {exc}")
    console.print("AVDs: " + (", ".join(avds) if avds else "(none)"))
    if sys.platform == "darwin":
        try:
            res = proc.run(["xcrun", "simctl", "list", "devices", "booted", "-j"], timeout_s=60)
            data = json.loads(res.stdout) if res.ok else {}
            booted = [
                f"{d['name']} ({runtime.rsplit('.', 1)[-1]})"
                for runtime, devs in data.get("devices", {}).items()
                for d in devs
                if d.get("state") == "Booted"
            ]
        except (ProcError, ValueError):
            booted = []
        console.print("iOS simulators booted (list only): " + (", ".join(booted) if booted else "(none)"))


@device_app.command("boot")
def device_boot(
    avd: Annotated[str, typer.Option("--avd", help="AVD name, e.g. qa_small.")],
    headless: Annotated[bool, typer.Option("--headless", help="Run without a window.")] = False,
    timeout: Annotated[float, typer.Option("--timeout", help="Boot timeout (s).")] = 240.0,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Boot an AVD and record it as self-booted (only those can be shut down)."""
    try:
        res = boot_avd(avd, registry=_registry(out_dir), headless=headless, timeout_s=timeout)
    except (DeviceError, ProcError) as exc:
        raise _fail(str(exc)) from exc
    console.print(res.message)
    console.print(f"serial: {res.serial}")


@device_app.command("shutdown")
def device_shutdown(
    self_booted: Annotated[bool, typer.Option("--self-booted", help="Required: only self-booted emulators.")] = False,
    device: DeviceOpt = None,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Shut down emulators flutter-qa booted itself. Nothing else is ever stopped."""
    if not self_booted:
        raise _fail("pass --self-booted (flutter-qa only shuts down emulators it booted)", 2)
    reg = _registry(out_dir)
    adb = AdbClient(None)
    targets = [device] if device else [e["serial"] for e in reg.entries()]
    if not targets:
        console.print("no self-booted emulators recorded; nothing to do")
        return
    code = 0
    for serial in targets:
        try:
            console.print(shutdown_self_booted(adb, reg, serial))
        except NotSelfBooted as exc:
            err.print(f"[bold red]refused:[/] {exc}")
            code = 1
        except ProcError as exc:
            err.print(f"[bold red]error:[/] {exc}")
            code = 1
    raise typer.Exit(code)


# --- app --------------------------------------------------------------------------------------
@app_app.command("install")
def app_install(
    apk: Annotated[Path, typer.Option("--apk", exists=True, dir_okay=False, help="APK to install.")],
    package: Annotated[str | None, typer.Option("--package", help="Expected package (checked).")] = None,
    device: DeviceOpt = None,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """adb install -r -t the APK."""
    inside = apk_package(apk)
    if package and inside and inside != package:
        raise _fail(f"{apk.name} contains package {inside}, not {package}; refusing to install")
    serial = _serial(device, out_dir)
    ctl = AndroidController(AdbClient(serial), package or inside or "unknown")
    try:
        console.print(ctl.install(apk))
    except (DeviceError, ProcError) as exc:
        raise _fail(str(exc)) from exc


@app_app.command("launch")
def app_launch(
    package: Annotated[str, typer.Option("--package", help="Package to launch.")],
    device: DeviceOpt = None,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Launch via monkey and confirm the app reaches the foreground."""
    serial = _serial(device, out_dir)
    ctl = AndroidController(AdbClient(serial), package)
    try:
        console.print(ctl.launch())
        deadline = time.monotonic() + 20
        fg, line = ctl.is_foreground()
        while not fg and time.monotonic() < deadline:
            time.sleep(1)
            fg, line = ctl.is_foreground()
    except (DeviceError, ProcError) as exc:
        raise _fail(str(exc)) from exc
    console.print(("foreground: " if fg else "NOT in foreground: ") + line)
    raise typer.Exit(0 if fg else 1)


# --- capture ----------------------------------------------------------------------------------
@capture_app.command("screenshot")
def capture_screenshot(
    device: DeviceOpt = None,
    out: Annotated[Path | None, typer.Option("--out", help="PNG path.")] = None,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Save a PNG screenshot (adb exec-out screencap -p)."""
    serial = _serial(device, out_dir)
    ctl = AndroidController(AdbClient(serial), "none.none")
    target = out or Path(".flutter-qa/captures") / f"screenshot-{time.strftime('%Y%m%d-%H%M%S')}.png"
    try:
        data = ctl.screenshot()
    except (DeviceError, ProcError) as exc:
        raise _fail(str(exc)) from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    console.print(f"saved {target} ({len(data)} bytes)")


@capture_app.command("logs")
def capture_logs(
    package: Annotated[str, typer.Option("--package", help="App package (logs filtered by its pid).")],
    seconds: Annotated[float, typer.Option("--seconds", min=1, max=3600, help="How long to capture.")] = 10,
    device: DeviceOpt = None,
    out: Annotated[Path | None, typer.Option("--out", help="Output file.")] = None,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Capture the app's logcat lines for N seconds (redacted). Does not clear logcat."""
    serial = _serial(device, out_dir)
    adb = AdbClient(serial)
    ctl = AndroidController(adb, package)
    try:
        pid = ctl.pid()
        if pid is None:
            raise _fail(f"{package} is not running (pidof returned nothing)")
        start = adb.shell("date", "+%s", timeout_s=15).stdout.strip()
        time.sleep(seconds)
        res = adb.cmd("logcat", "-d", "-v", "threadtime", "-T", f"{start}.000", "--pid", str(pid), timeout_s=60)
    except ProcError as exc:
        raise _fail(str(exc)) from exc
    target = out or Path(".flutter-qa/captures") / f"logcat-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(redact.redact(res.stdout), encoding="utf-8")
    console.print(f"saved {target} ({len(res.stdout.splitlines())} lines, pid {pid}, {seconds:g} s)")


# --- test -------------------------------------------------------------------------------------
_STATUS_STYLE = {
    Status.PASSED: "green",
    Status.FAILED: "bold red",
    Status.BLOCKED: "yellow",
    Status.NOT_EXECUTED: "dim",
    Status.ERROR: "magenta",
}


def _print_case(tc: TestCase) -> None:
    text = tc.reason if tc.reason and tc.status != Status.PASSED else tc.actual
    console.print(f"  [{_STATUS_STYLE[tc.status]}]{tc.status.value:>12}[/]  {tc.id:<8} {tc.title}: {text}")


@app.command("test")
def test_cmd(
    config: Annotated[Path | None, typer.Option("--config", help="flutter-qa YAML config.")] = None,
    apk: Annotated[Path | None, typer.Option("--apk", help="APK (with --package).")] = None,
    package: Annotated[str | None, typer.Option("--package", help="Android package.")] = None,
    device: DeviceOpt = None,
    boot: Annotated[str | None, typer.Option("--boot", help="Boot this AVD first (self-booted).")] = None,
    reset: Annotated[bool, typer.Option("--reset", help="pm clear the package before launch.")] = False,
    action: Annotated[
        list[str] | None,
        typer.Option(
            "--action",
            help="Post-launch action, repeatable: tap:<selector> | long-press:<selector> (after config steps).",
        ),
    ] = None,
    headless: Annotated[bool, typer.Option("--headless/--window", help="With --boot.")] = True,
    out_dir: Annotated[Path | None, typer.Option("--out-dir", help="Override reporting.out_dir.")] = None,
) -> None:
    """Smoke-test an APK: install, launch, foreground, idle, screenshot, hierarchy, logs, scans.

    Exit codes: 0 passed, 1 failed, 2 blocked (no device), 3 error/incomplete.
    """
    try:
        if config is not None and (apk is not None or package is not None):
            raise ConfigError("use either --config or --apk/--package, not both")
        if config is not None:
            loaded = load_config(config)
        elif apk is not None and package is not None:
            loaded = LoadedConfig(config=config_from_cli(apk, package, device), path=None)
        else:
            raise ConfigError("pass --config FILE, or --apk PATH and --package PKG")
        # Config `steps:` run first, then any --action options (same semantics).
        actions = [Action.parse(a) for a in [*loaded.config.step_actions, *(action or [])]]
    except (ConfigError, ValueError) as exc:
        raise _fail(str(exc), 64) from exc
    cfg = loaded.config
    for w in loaded.warnings:
        err.print(f"[yellow]warning:[/] {w}")
    redact.register_env(loaded.env_names)
    root = out_dir or Path(cfg.reporting.out_dir)
    registry = _registry(root)
    apk_path = Path(cfg.input.apk) if cfg.input.apk else None
    if apk_path is None:
        raise _fail("Phase 1 runs need an APK (input.mode: apk)", 64)
    if apk_path.is_file():
        inside = apk_package(apk_path)
        if inside and inside != cfg.app.android_package:
            raise _fail(f"{apk_path.name} contains {inside}, not {cfg.app.android_package}; refusing", 64)

    run_id = make_run_id(cfg.app.name)
    store = ArtifactStore(root / run_id)
    self_booted = False
    reason: str | None = None
    serial: str | None = None
    adb = AdbClient(None)
    try:
        if boot:
            res = boot_avd(boot, registry=registry, headless=headless)
            console.print(res.message)
            serial, self_booted = res.serial, res.self_booted
        else:
            target = device or cfg.targets[0].device
            serial, reason = resolve_target(target, adb, registry)
            self_booted = bool(serial and registry.get(serial))
    except (DeviceError, ProcError) as exc:
        reason = f"could not get a device: {exc}"
    controller = (
        AndroidController(adb.for_serial(serial), cfg.app.android_package, registry=registry) if serial else None
    )
    ctx = RunContext(
        run_id=run_id,
        app_name=cfg.app.name,
        package=cfg.app.android_package,
        apk=apk_path,
        environment=cfg.environment.name,
        artifacts=store,
        controller=controller,
        device_reason=reason,
        self_booted=self_booted,
        reset=reset,
        actions=actions,
        on_case=_print_case,
    )
    console.print(f"run {run_id} on {serial or 'no device'}")
    report = execute(ctx, SmokeEngine(), list(cfg.reporting.formats))
    for f in report.findings:
        console.print(f"  [bold]{f.severity.value:>8}[/] {f.id} {f.category}: {f.actual[:140]}")
    console.print(f"verdict: [bold]{report.verdict.value.upper()}[/]  run dir: {store.run_dir}")
    raise typer.Exit(EXIT_CODES[report.verdict])


# --- report / clean ---------------------------------------------------------------------------
@app.command("report")
def report_cmd(
    latest: Annotated[bool, typer.Option("--latest", help="Show the newest run.")] = False,
    json_out: Annotated[bool, typer.Option("--json", help="Print report.json instead.")] = False,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Print a run report (Phase 1: --latest)."""
    if not latest:
        raise _fail("pass --latest", 64)
    run = latest_run_dir(out_dir)
    if run is None:
        raise _fail(f"no runs under {out_dir}")
    name = "report.json" if json_out else "report.md"
    path = run / name
    if not path.is_file():
        raise _fail(f"{path} not found (run did not finish?)")
    text = path.read_text(encoding="utf-8")
    if json_out:
        typer.echo(text)
    else:
        console.print(Markdown(text))
    console.print(f"[dim]{path}[/]")


@app.command("clean")
def clean_cmd(
    older_than: Annotated[str, typer.Option("--older-than", help="Age, e.g. 7d, 12h.")] = "7d",
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Only list what would be deleted.")] = False,
    out_dir: OutDir = Path(DEFAULT_OUT),
) -> None:
    """Delete run dirs under out_dir older than --older-than. Nothing else is touched."""
    try:
        age = parse_duration(older_than)
    except ValueError as exc:
        raise _fail(str(exc), 64) from exc
    removed = clean_runs(out_dir, age, dry_run=dry_run)
    verb = "would delete" if dry_run else "deleted"
    for p in removed:
        console.print(f"{verb} {p}")
    console.print(f"{verb} {len(removed)} run dir(s) older than {older_than} under {out_dir}")


# --- config -----------------------------------------------------------------------------------
@config_app.command("validate")
def config_validate(file: Annotated[Path, typer.Argument(help="Config file.")]) -> None:
    """Validate a config file."""
    try:
        loaded = load_config(file)
    except ConfigError as exc:
        raise _fail(str(exc), 1) from exc
    for w in loaded.warnings:
        err.print(f"[yellow]warning:[/] {w}")
    c = loaded.config
    console.print(f"[green]valid[/]: {file} (app {c.app.name}, package {c.app.android_package}, mode {c.input.mode})")


@config_app.command("schema")
def config_schema() -> None:
    """Print the config JSON schema."""
    typer.echo(json.dumps(json_schema(), indent=2))


__all__ = ["apk_package", "app", "require_tool"]
