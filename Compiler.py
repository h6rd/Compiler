import os
import sys
import shutil
import subprocess
import time
import platform
import zipfile
import ssl
import tempfile
import argparse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import (
        Progress,
        SpinnerColumn,
        TextColumn,
        BarColumn,
        MofNCompleteColumn,
        TimeElapsedColumn,
    )
    from rich.table import Table
    from rich.text import Text

    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False

if getattr(sys, "frozen", False):
    SCRIPT_DIR = Path(sys.executable).parent
else:
    SCRIPT_DIR = Path(__file__).resolve().parent

APP_NAME = "d2pfx_compiler"
ADDON_NAME = "dota2pornfx"


def get_data_dir():
    override = os.environ.get("D2PFX_HOME")
    if override:
        return Path(override)
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif IS_MAC:
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME


DATA_DIR = get_data_dir()
TOOLS_DIR = DATA_DIR / "resourcecompiler"

RELEASE_URL = "https://github.com/Dota-Modding-Community/workshoptools/releases/latest/download/resourcecompiler.zip"
LOCAL_ZIP = SCRIPT_DIR / "resourcecompiler.zip"

DOTA_CONTENT = None
DOTA_GAME = None
COMPILER = None

FILE_CONFIGS = {
    "png": {
        "content_subdir": "panorama/images",
        "game_subdir": "panorama/images",
        "output_ext": ".vtex_c",
        "needs_xml": True,
        "compile_method": "xml",
    },
    "svg": {
        "content_subdir": "panorama/images",
        "game_subdir": "panorama/images",
        "output_ext": ".vsvg_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "css": {
        "content_subdir": "panorama/styles",
        "game_subdir": "panorama/styles",
        "output_ext": ".vcss_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "js": {
        "content_subdir": "panorama/scripts",
        "game_subdir": "panorama/scripts",
        "output_ext": ".vjs_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "xml": {
        "content_subdir": "panorama/layout",
        "game_subdir": "panorama/layout",
        "output_ext": ".vxml_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "vpcf": {
        "content_subdir": "particles",
        "game_subdir": "particles",
        "output_ext": ".vpcf_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "mp3": {
        "content_subdir": "sounds",
        "game_subdir": "sounds",
        "output_ext": ".vsnd_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "wav": {
        "content_subdir": "sounds",
        "game_subdir": "sounds",
        "output_ext": ".vsnd_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
    "vsndevts": {
        "content_subdir": "soundevents/voscripts",
        "game_subdir": "soundevents/voscripts",
        "output_ext": ".vsndevts_c",
        "needs_xml": False,
        "compile_method": "direct",
    },
}

WORK_SUBDIRS = sorted({c["content_subdir"] for c in FILE_CONFIGS.values()})


@dataclass
class Job:
    src: Path
    dest_dir: Path
    ext: str
    config: dict
    done: bool = False
    error: str = ""
    log: str = ""

    @property
    def name(self):
        return self.src.name

    @property
    def compiled_name(self):
        if self.ext == "png":
            return f"{self.src.stem}_png.vtex_c"
        return f"{self.src.stem}{self.config['output_ext']}"

    @property
    def final_name(self):
        return f"{self.src.stem}{self.config['output_ext']}"


def print_ascii_art():
    if HAS_RICH:
        width = console.size.width
        PURPLE = "#B486FF"
        WHITE = "white"

        lines = [
            r" ██████╗ ██████╗ ███╗   ███╗██████╗ ██╗██╗     ███████╗██████╗ ",
            r"██╔════╝██╔═══██╗████╗ ████║██╔══██╗██║██║     ██╔════╝██╔══██╗",
            r"██║     ██║   ██║██╔████╔██║██████╔╝██║██║     █████╗  ██████╔╝",
            r"██║     ██║   ██║██║╚██╔╝██║██╔═══╝ ██║██║     ██╔══╝  ██╔══██╗",
            r"╚██████╗╚██████╔╝██║ ╚═╝ ██║██║     ██║███████╗███████╗██║  ██║",
            r" ╚═════╝ ╚═════╝ ╚═╝     ╚═╝╚═╝     ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝",
            "by @dota2pornfx",
        ]

        console.print()
        for line in lines[:-1]:
            console.print(Text(line.center(width), style=PURPLE))
        console.print(Text(lines[-1].center(width), style=WHITE))
        console.print()
    else:
        print("Compiler")
        print("by @dota2pornfx")


def print_status(message, status="info"):
    if HAS_RICH:
        marks = {
            "success": ("✓", "green"),
            "error": ("✗", "red"),
            "warning": ("!", "yellow"),
        }
        mark, style = marks.get(status, ("→", "cyan"))
        console.print(Text.assemble((mark, style), " ", str(message)))
    else:
        prefix = {
            "success": "[OK]",
            "error": "[ERR]",
            "warning": "[WARN]",
            "info": "→",
        }.get(status, "→")
        print(f"{prefix} {message}")


def print_compiler_output(output, title="resourcecompiler.exe output"):
    if not output or not output.strip():
        return
    text = output.strip()
    if len(text) > 2500:
        text = "...\n" + text[-2500:]
    if HAS_RICH:
        console.print(Panel(Text(text), title=title, border_style="red", expand=False))
    else:
        print(f"--- {title} ---")
        print(text)
        print("------------------------------------")


def get_ssl_context():
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass

    for path in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
        "/etc/ssl/ca-bundle.pem",
    ):
        if os.path.exists(path):
            try:
                return ssl.create_default_context(cafile=path)
            except Exception:
                continue

    return ssl.create_default_context()


def download_url_to_file(url, dest_path, timeout=30):
    ctx = get_ssl_context()
    with (
        urllib.request.urlopen(url, context=ctx, timeout=timeout) as response,
        open(dest_path, "wb") as out_file,
    ):
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_pct = -1
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out_file.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                if pct != last_pct:
                    last_pct = pct
                    print(
                        f"\r  {done / 1e6:.0f}/{total / 1e6:.0f} MB ({pct}%)",
                        end="",
                        flush=True,
                    )
        if total:
            print()


def silent_remove(path):
    try:
        os.remove(path)
    except Exception:
        pass


def tools_ready(path=None):
    path = Path(path) if path else TOOLS_DIR
    return (path / "game" / "bin" / "win64" / "resourcecompiler.exe").exists() and (
        path / "game" / "dota"
    ).is_dir()


def shrink_on_disk(path):
    if not IS_WINDOWS:
        return
    try:
        subprocess.run(
            ["compact", "/C", "/S", "/A", "/I", "/Q", "/EXE:LZX", "*"],
            cwd=str(path),
            capture_output=True,
            timeout=900,
        )
    except Exception:
        pass


def install_tools():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_zip = tempfile.mkstemp(suffix=".zip", prefix="d2pfx_")
    os.close(fd)

    print_status(
        "Downloading resourcecompiler (Dota-Modding-Community/workshoptools)..."
    )
    try:
        download_url_to_file(RELEASE_URL, tmp_zip)
        zip_path = tmp_zip
    except Exception as e:
        print()
        if LOCAL_ZIP.exists():
            print_status(
                f"Download failed ({e}), using local {LOCAL_ZIP.name}", "warning"
            )
            zip_path = str(LOCAL_ZIP)
        else:
            print_status(f"Download failed: {e}", "error")
            print_status(
                f"Put {LOCAL_ZIP.name} next to the script to work offline.", "info"
            )
            silent_remove(tmp_zip)
            return False

    staging = DATA_DIR / "_install_tmp"
    try:
        shutil.rmtree(staging, ignore_errors=True)
        print_status("Extracting...")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(staging)
        new_dir = staging / "resourcecompiler"
        if not tools_ready(new_dir):
            raise RuntimeError("archive has no game/bin/win64/resourcecompiler.exe")
        shutil.rmtree(TOOLS_DIR, ignore_errors=True)
        os.replace(new_dir, TOOLS_DIR)
    except Exception as e:
        print_status(f"Install failed: {e}", "error")
        return False
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        silent_remove(tmp_zip)

    shrink_on_disk(TOOLS_DIR)
    print_status(f"Installed to {TOOLS_DIR}", "success")
    return True


def initialize_paths(force_update=False):
    global DOTA_CONTENT, DOTA_GAME, COMPILER

    if not IS_WINDOWS and not shutil.which("wine"):
        print_status("Wine not found in PATH, install it", "error")
        return False

    if force_update or not tools_ready():
        if not install_tools():
            return False

    DOTA_CONTENT = str(TOOLS_DIR / "content" / "dota_addons" / ADDON_NAME)
    DOTA_GAME = str(TOOLS_DIR / "game" / "dota_addons" / ADDON_NAME)
    COMPILER = str(TOOLS_DIR / "game" / "bin" / "win64" / "resourcecompiler.exe")

    for sub in WORK_SUBDIRS:
        os.makedirs(os.path.join(DOTA_CONTENT, sub), exist_ok=True)
        os.makedirs(os.path.join(DOTA_GAME, sub), exist_ok=True)

    return True


def to_compiler_path(path):
    path = str(path)
    if IS_WINDOWS:
        return path
    return os.path.abspath(path)


def build_compiler_cmd(*args):
    prefix = [] if IS_WINDOWS else ["wine"]
    return prefix + [str(COMPILER)] + list(args)


def run_compiler(cmd, timeout):
    env = os.environ.copy()
    if not IS_WINDOWS:
        env.setdefault("WINEDEBUG", "-all")
    return subprocess.run(
        cmd, capture_output=True, text=True, errors="replace", timeout=timeout, env=env
    )


def compile_cmd(args, timeout):
    try:
        result = run_compiler(build_compiler_cmd(*args), timeout)
        return result.returncode == 0, (result.stdout or "") + (result.stderr or "")
    except Exception as e:
        return False, str(e)


def compile_direct(file_path):
    return compile_cmd(["-f", to_compiler_path(file_path)], 120)


def compile_dir(content_dir, count):
    sep = "\\" if IS_WINDOWS else "/"
    pattern = f"{to_compiler_path(content_dir)}{sep}*.*"
    return compile_cmd(["-r", pattern], min(1800, 120 + 10 * count))


def write_png_xml(names):
    xml_path = os.path.join(DOTA_CONTENT, "panorama", "images", "111.xml")
    images = []
    for i, name in enumerate(names):
        src = quoteattr("file://{images}/" + name)
        images.append(f'<Image id="img{i}" class="SeqImg" src={src} />')
    body = "\n".join(images)
    xml_content = f'<root>\n<Panel class="AddonLoadingRoot">\n{body}\n</Panel>\n</root>'
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write(xml_content)


def wipe_dir(path):
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path, exist_ok=True)


def clean_workdirs():
    for sub in WORK_SUBDIRS:
        wipe_dir(os.path.join(DOTA_CONTENT, sub))
        wipe_dir(os.path.join(DOTA_GAME, sub))


def job_content_path(job):
    return Path(DOTA_CONTENT) / job.config["content_subdir"] / job.name


def job_game_path(job):
    return Path(DOTA_GAME) / job.config["game_subdir"] / job.compiled_name


def stage_job(job):
    dst = job_content_path(job)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(job.src, dst)


def wait_for_outputs(jobs, timeout=2.0):
    deadline = time.time() + timeout
    while True:
        missing = [j for j in jobs if not job_game_path(j).exists()]
        if not missing or time.time() >= deadline:
            return
        time.sleep(0.25)


def deliver(job, delete_source):
    src = job_game_path(job)
    dst = job.dest_dir / job.final_name
    try:
        job.dest_dir.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.unlink()
        shutil.move(str(src), str(dst))
    except Exception as e:
        job.error = f"move: {e}"
        return False
    job.done = True
    job.error = ""
    if delete_source:
        try:
            job.src.unlink()
        except Exception:
            pass
    return True


def retry_single(job, delete_source):
    sub = job.config["content_subdir"]
    wipe_dir(os.path.join(DOTA_CONTENT, sub))
    wipe_dir(os.path.join(DOTA_GAME, sub))
    try:
        stage_job(job)
    except Exception as e:
        job.error = f"copy: {e}"
        return

    if job.ext == "png":
        write_png_xml([job.name])
        ok, out = compile_dir(os.path.join(DOTA_CONTENT, sub), 1)
    else:
        ok, out = compile_direct(job_content_path(job))

    wait_for_outputs([job])
    if job_game_path(job).exists():
        deliver(job, delete_source)
    else:
        job.error = "output not found"
        job.log = out


def build_rounds(jobs):
    rounds = []
    remaining = list(jobs)
    while remaining:
        taken = []
        deferred = []
        in_keys = set()
        out_keys = set()
        for job in remaining:
            in_key = (job.config["content_subdir"], job.name.lower())
            out_key = (job.config["game_subdir"], job.compiled_name.lower())
            if in_key in in_keys or out_key in out_keys:
                deferred.append(job)
            else:
                in_keys.add(in_key)
                out_keys.add(out_key)
                taken.append(job)
        rounds.append(taken)
        remaining = deferred
    return rounds


class ProgressTracker:
    def __init__(self, total):
        self.total = total
        self.done = 0
        self.progress = None
        self.task = None

    def __enter__(self):
        if HAS_RICH:
            self.progress = Progress(
                SpinnerColumn(style="#B486FF"),
                TextColumn("{task.description}"),
                BarColumn(complete_style="#B486FF", finished_style="green"),
                MofNCompleteColumn(),
                TimeElapsedColumn(),
                console=console,
                transient=True,
            )
            self.progress.start()
            self.task = self.progress.add_task("Starting".ljust(30), total=self.total)
        return self

    def __exit__(self, *exc):
        if self.progress:
            self.progress.stop()
        else:
            print()

    def note(self, text):
        if self.progress:
            self.progress.update(self.task, description=text[:30].ljust(30))

    def tick(self):
        self.done += 1
        if self.progress:
            self.progress.advance(self.task)
        else:
            print(f"\r[{self.done}/{self.total}]", end="", flush=True)


def process_round(jobs, delete_source, tracker):
    clean_workdirs()

    staged = []
    for job in jobs:
        try:
            stage_job(job)
            staged.append(job)
        except Exception as e:
            job.error = f"copy: {e}"
            tracker.tick()

    groups = {}
    for job in staged:
        groups.setdefault(job.config["content_subdir"], []).append(job)

    for sub, group in groups.items():
        pngs = [j.name for j in group if j.ext == "png"]
        if pngs:
            write_png_xml(pngs)
        tracker.note(f"Compiling {sub}")
        ok, out = compile_dir(os.path.join(DOTA_CONTENT, sub), len(group))
        wait_for_outputs(group)
        for job in group:
            if job_game_path(job).exists():
                deliver(job, delete_source)
                tracker.tick()
            else:
                job.error = "output not found"
                job.log = out

    for job in staged:
        if not job.done and not job.error.startswith("move") and job.error != "":
            tracker.note(f"Retrying {job.name}")
            retry_single(job, delete_source)
            tracker.tick()

    clean_workdirs()


def collect_jobs(paths, out_dir):
    jobs = []
    seen = set()

    def add(file_path, dest_dir):
        ext = file_path.suffix[1:].lower()
        if ext not in FILE_CONFIGS:
            return
        key = file_path.resolve()
        if key in seen:
            return
        seen.add(key)
        jobs.append(Job(file_path, dest_dir, ext, FILE_CONFIGS[ext]))

    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file():
            add(p, out_dir if out_dir else p.parent)
        elif p.is_dir():
            root = p.resolve()
            for current, dirs, files in os.walk(root):
                dirs[:] = sorted(
                    d for d in dirs if not d.startswith(".") and d != "__pycache__"
                )
                for f in sorted(files):
                    fp = Path(current) / f
                    if out_dir:
                        dest = out_dir / root.name / fp.parent.relative_to(root)
                    else:
                        dest = fp.parent
                    add(fp, dest)
        else:
            print_status(f"Not found: {raw}", "warning")
    return jobs


def show_found(jobs):
    counts = {}
    for j in jobs:
        counts[j.ext.upper()] = counts.get(j.ext.upper(), 0) + 1
    folders = len({j.src.parent for j in jobs})

    if HAS_RICH:
        console.print(
            f"\nFound [cyan]{len(jobs)}[/cyan] files in [cyan]{folders}[/cyan] folders:\n"
        )
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column(style="cyan")
        table.add_column(style="white")
        for ext, count in sorted(counts.items()):
            table.add_row(ext, f"{count} file{'s' if count > 1 else ''}")
        console.print(table)
        console.print()
    else:
        print(f"\nFound {len(jobs)} file(s) in {folders} folder(s)")
        for ext, count in sorted(counts.items()):
            print(f"  {ext}: {count}")
        print()


def report_results(jobs):
    for job in jobs:
        print_status(job.name, "success" if job.done else "error")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Mass compiler for Dota 2 panorama/particle/sound resources"
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="files or folders (folders are scanned recursively); default: script folder",
    )
    parser.add_argument(
        "--out",
        help="write results here, mirroring the folder structure, instead of next to the sources",
    )
    parser.add_argument(
        "--keep-source",
        action="store_true",
        help="do not delete source files after successful compile",
    )
    parser.add_argument(
        "--update", action="store_true", help="re-download resourcecompiler"
    )
    parser.add_argument(
        "--where",
        action="store_true",
        help="print where resourcecompiler is stored and exit",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="never wait for Enter / countdown at the end",
    )
    return parser.parse_args()


def pause(args):
    if not args.no_wait:
        input("\nPress Enter to exit...")


def main():
    args = parse_args()

    if args.where:
        print(TOOLS_DIR)
        return

    print_ascii_art()

    if not initialize_paths(args.update):
        pause(args)
        return

    if args.update and not args.paths:
        pause(args)
        return

    paths = args.paths or [str(SCRIPT_DIR)]
    out_dir = Path(args.out).expanduser().resolve() if args.out else None
    jobs = collect_jobs(paths, out_dir)

    if not jobs:
        print_status("No supported files found", "warning")
        supported = ", ".join(FILE_CONFIGS.keys())
        if HAS_RICH:
            console.print(f"\n[dim]Supported formats:[/dim] {supported}")
        else:
            print(f"\nSupported formats: {supported}")
        pause(args)
        return

    show_found(jobs)

    started = time.time()
    rounds = build_rounds(jobs)
    with ProgressTracker(len(jobs)) as tracker:
        for round_jobs in rounds:
            process_round(round_jobs, not args.keep_source, tracker)
    report_results(jobs)

    success_count = sum(1 for j in jobs if j.done)
    failed = [j for j in jobs if not j.done]

    for job in failed:
        print_compiler_output(job.log, title=str(job.src))

    elapsed = time.time() - started
    if HAS_RICH:
        console.print()
        summary = f"[green]{success_count}[/green] files compiled successfully"
        if failed:
            summary += f" • [red]{len(failed)} failed[/red]"
        summary += f" • {elapsed:.1f}s"
        console.print(summary)
    else:
        print(
            f"\nCompleted: {success_count} successful, {len(failed)} failed in {elapsed:.1f}s"
        )

    if args.no_wait:
        return

    if not failed and success_count > 0:
        for remaining in (3, 2, 1):
            if HAS_RICH:
                console.print(f"[dim]Closing in {remaining}...[/dim]", end="\r")
            else:
                print(f"Closing in {remaining}...", end="\r")
            time.sleep(1)
        if HAS_RICH:
            console.print(" " * 30, end="\r")
    else:
        input("\nPress Enter to exit...")


if __name__ == "__main__":
    main()