import os
import sys
import shutil
import subprocess
import time
import platform
import string
import zipfile
import ssl
import urllib.request
import re
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"
IS_LINUX = platform.system() == "Linux"
IS_MAC = platform.system() == "Darwin"

if IS_WINDOWS:
    import winreg

try:
    from rich.console import Console
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich import box
    HAS_RICH = True
    console = Console()
except ImportError:
    HAS_RICH = False

if getattr(sys, 'frozen', False):
    SCRIPT_DIR = Path(sys.executable).parent
else:
    SCRIPT_DIR = Path(__file__).parent

OUTPUT_DIR = SCRIPT_DIR

RESCOMP_OVERRIDE_DIR = SCRIPT_DIR / "bin" / "resourcecompiler"

TOOLS_SUBPATHS = [
    os.path.join("game", "bin"),
    os.path.join("game", "core"),
    os.path.join("game", "dota", "bin"),
    os.path.join("game", "dota", "tools"),
    os.path.join("game", "dota", "gameinfo.gi"),
]

DOTA_CONTENT = None
DOTA_GAME = None
COMPILER = None

COMPILER_URL = "https://raw.githubusercontent.com/h6rd/Compiler/refs/heads/main/d2pfx_compiler.zip"
LOCAL_COMPILER_ZIP = SCRIPT_DIR / "d2pfx_compiler.zip"

FILE_CONFIGS = {
    'png': {
        'content_subdir': 'panorama/images',
        'game_subdir': 'panorama/images',
        'output_ext': '.vtex_c',
        'needs_xml': True,
        'compile_method': 'xml'
    },
    'svg': {
        'content_subdir': 'panorama/images',
        'game_subdir': 'panorama/images',
        'output_ext': '.vsvg_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'css': {
        'content_subdir': 'panorama/styles',
        'game_subdir': 'panorama/styles',
        'output_ext': '.vcss_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'js': {
        'content_subdir': 'panorama/scripts',
        'game_subdir': 'panorama/scripts',
        'output_ext': '.vjs_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'xml': {
        'content_subdir': 'panorama/layout',
        'game_subdir': 'panorama/layout',
        'output_ext': '.vxml_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'vpcf': {
        'content_subdir': 'particles',
        'game_subdir': 'particles',
        'output_ext': '.vpcf_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'mp3': {
        'content_subdir': 'sounds',
        'game_subdir': 'sounds',
        'output_ext': '.vsnd_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'wav': {
        'content_subdir': 'sounds',
        'game_subdir': 'sounds',
        'output_ext': '.vsnd_c',
        'needs_xml': False,
        'compile_method': 'direct'
    },
    'vsndevts': {
        'content_subdir': 'soundevents/voscripts',
        'game_subdir': 'soundevents/voscripts',
        'output_ext': '.vsndevts_c',
        'needs_xml': False,
        'compile_method': 'direct'
    }
}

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
            "by @dota2pornfx"
        ]                                                    

        console.print()
        for line in lines[:-1]:
            console.print(Text(line.center(width), style=PURPLE))
        console.print(Text(lines[-1].center(width), style=WHITE))
        console.print()
    else:
        print("VPKTool")
        print("by @dota2pornfx")

def print_status(message, status="info"):
    if HAS_RICH:
        if status == "success":
            console.print(f"[green]✓[/green] {message}")
        elif status == "error":
            console.print(f"[red]✗[/red] {message}")
        elif status == "warning":
            console.print(f"[yellow]![/yellow] {message}")
        else:
            console.print(f"[cyan]→[/cyan] {message}")
    else:
        prefix = {"success": "[OK]", "error": "[ERR]", "warning": "[WARN]", "info": "→"}.get(status, "→")
        print(f"{prefix} {message}")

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
    with urllib.request.urlopen(url, context=ctx, timeout=timeout) as response, open(dest_path, "wb") as out_file:
        shutil.copyfileobj(response, out_file)

def find_steam_path_windows():
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")
        steam_path = winreg.QueryValueEx(key, "InstallPath")[0]
        winreg.CloseKey(key)
        return steam_path
    except:
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam")
            steam_path = winreg.QueryValueEx(key, "InstallPath")[0]
            winreg.CloseKey(key)
            return steam_path
        except:
            return None

def find_steam_roots_unix():
    home = os.path.expanduser("~")
    if IS_MAC:
        candidates = [os.path.join(home, "Library", "Application Support", "Steam")]
    else:
        candidates = [
            os.path.join(home, ".local", "share", "Steam"),
            os.path.join(home, ".steam", "steam"),
            os.path.join(home, ".steam", "root"),
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam", "data", "Steam"),
        ]
    return [c for c in candidates if os.path.exists(c)]

def find_steam_path():
    if IS_WINDOWS:
        return find_steam_path_windows()
    roots = find_steam_roots_unix()
    return roots[0] if roots else None

def validate_dota_path(path, verbose=False):
    if not os.path.exists(path):
        if verbose:
            print_status(f"  Path does not exist: {path}", "warning")
        return False

    compiler_path = os.path.join(path, "game", "bin", "win64", "resourcecompiler.exe")
    game_folder = os.path.join(path, "game", "dota")

    compiler_exists = os.path.exists(compiler_path)
    game_folder_exists = os.path.exists(game_folder)

    if verbose:
        if not compiler_exists:
            print_status(f"  Found {path}, but resourcecompiler.exe is missing ({compiler_path})", "warning")
            print_status("  Looks like \"Dota 2 Workshop Tools\" isn't installed in Steam (Steam -> Dota 2 -> DLC -> Workshop Tools)", "warning")
        if not game_folder_exists:
            print_status(f"  Missing folder: {game_folder}", "warning")

    return compiler_exists and game_folder_exists

def get_steam_library_paths(steam_path):
    paths = [os.path.join(steam_path, "steamapps", "common", "dota 2 beta")]
    
    library_file = os.path.join(steam_path, "steamapps", "libraryfolders.vdf")
    if os.path.exists(library_file):
        try:
            with open(library_file, 'r', encoding='utf-8') as f:
                content = f.read()

            lib_paths = re.findall(r'"path"\s+"([^"]+)"', content)
            for lib_path in lib_paths:
                lib_path = lib_path.replace("\\\\", "\\")
                paths.append(os.path.join(lib_path, "steamapps", "common", "dota 2 beta"))
        except Exception as e:
            print_status(f"Error parsing library folders: {e}", "error")
            
    return paths

def find_dota_path():
    possible_paths = []
    drive_fallback_paths = set()

    if IS_WINDOWS:
        steam_path = find_steam_path()
        if steam_path:
            print_status("Found Steam")
            possible_paths.extend(get_steam_library_paths(steam_path))

        available_drives = [f"{letter}:\\" for letter in string.ascii_uppercase if os.path.exists(f"{letter}:\\")]
        common_paths = [
            "SteamLibrary\\steamapps\\common\\dota 2 beta",
            "Steam\\steamapps\\common\\dota 2 beta",
            "Program Files (x86)\\Steam\\steamapps\\common\\dota 2 beta",
            "Program Files\\Steam\\steamapps\\common\\dota 2 beta",
        ]
        for drive in available_drives:
            for cp in common_paths:
                full_path = os.path.join(drive, cp)
                possible_paths.append(full_path)
                drive_fallback_paths.add(os.path.normpath(full_path))
    else:
        roots = find_steam_roots_unix()
        for steam_path in roots:
            print_status(f"Checking Steam at {steam_path}")
            possible_paths.extend(get_steam_library_paths(steam_path))

    unique_paths = []
    for p in possible_paths:
        norm_p = os.path.normpath(p)
        if norm_p not in unique_paths:
            unique_paths.append(norm_p)

    invalid_existing_paths = []
    for path in unique_paths:
        if os.path.exists(path):
            if validate_dota_path(path, verbose=False):
                if path in drive_fallback_paths:
                    print_status(f"Found Dota 2 at {path}", "success")
                return path
            else:
                invalid_existing_paths.append(path)

    for path in invalid_existing_paths:
        validate_dota_path(path, verbose=True)

    return None

def download_compiler(dota_path):
    print_status("Downloading compiler addon[white]...[/white]")

    content_addons = os.path.join(dota_path, "content", "dota_addons")
    game_addons = os.path.join(dota_path, "game", "dota_addons")

    os.makedirs(content_addons, exist_ok=True)
    os.makedirs(game_addons, exist_ok=True)

    downloaded_zip_path = os.path.join(SCRIPT_DIR, "d2pfx_compiler_download.tmp.zip")
    zip_path = None
    is_temp_download = False

    try:
        download_url_to_file(COMPILER_URL, downloaded_zip_path)
        zip_path = downloaded_zip_path
        is_temp_download = True
    except Exception as e:
        if os.path.exists(LOCAL_COMPILER_ZIP):
            print_status(f"Download failed ({e}), using local fallback: {LOCAL_COMPILER_ZIP.name}", "warning")
            zip_path = str(LOCAL_COMPILER_ZIP)
        else:
            print_status(f"Failed to download addon: {e}", "error")
            print_status(f"Place {LOCAL_COMPILER_ZIP.name} next to the script to work offline.", "info")
            return False

    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(content_addons)

        game_img_compiler = os.path.join(game_addons, "d2pfx_compiler")
        os.makedirs(os.path.join(game_img_compiler, "panorama", "images"), exist_ok=True)
        print_status("Addon installed successfully", "success")
    except Exception as e:
        print_status(f"Failed to extract addon archive: {e}", "error")
        return False

    if is_temp_download:
        try:
            os.remove(zip_path)
        except:
            pass
    return True

def extract_workshop_tools(dota_path):
    compiler_check = os.path.join(dota_path, "game", "bin", "win64", "resourcecompiler.exe")
    if not os.path.exists(compiler_check):
        print_status(
            "resourcecompiler.exe not found in the current Dota 2 install.",
            "error",
        )
        print_status(
            "In Steam: right-click Dota 2 -> Properties -> Compatibility -> "
            "enable Force use of Proton Experimental, then restart Steam.",
            "info",
        )
        return False

    print_status(f"Copying Workshop Tools files to {RESCOMP_OVERRIDE_DIR}...")
    ok = True
    for rel in TOOLS_SUBPATHS:
        src = os.path.join(dota_path, rel)
        dst = os.path.join(str(RESCOMP_OVERRIDE_DIR), rel)

        if not os.path.exists(src):
            print_status(f"  Skipping (not found): {rel}", "warning")
            continue

        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
        except Exception as e:
            print_status(f"  Failed to copy {rel}: {e}", "error")
            ok = False

    if ok:
        print_status(
            "Done. Dota 2 can now be switched back to Steam Runtime - "
            "compilation will keep using the copied files.",
            "success",
        )
    return ok

def initialize_paths():
    global DOTA_CONTENT, DOTA_GAME, COMPILER

    if not IS_WINDOWS and not shutil.which("wine"):
        print_status("Wine not found in PATH, install it", "error")
        return False

    if RESCOMP_OVERRIDE_DIR.exists():
        dota_path = str(RESCOMP_OVERRIDE_DIR)
        print_status(f"Using extracted resourcecompiler dir: {dota_path}", "info")
        if not validate_dota_path(dota_path, verbose=True):
            print_status(
                "resourcecompiler dir exists, but game/bin/win64/resourcecompiler.exe or game/dota is missing inside it",
                "error",
            )
            return False
    else:
        dota_path = find_dota_path()
        if not dota_path:
            print_status("Could not find Dota 2 installation", "error")
            if not IS_WINDOWS:
                print_status(
                    f"You can manually extract Workshop Tools (content/ and game/ folders) into: {RESCOMP_OVERRIDE_DIR}",
                    "info",
                )
            return False

        if not IS_WINDOWS:
            print_status(
                "Workshop Tools mount found - extracting a portable copy...",
                "info",
            )
            if extract_workshop_tools(dota_path):
                dota_path = str(RESCOMP_OVERRIDE_DIR)

    DOTA_CONTENT = os.path.join(dota_path, "content", "dota_addons", "d2pfx_compiler")
    DOTA_GAME = os.path.join(dota_path, "game", "dota_addons", "d2pfx_compiler")
    COMPILER = os.path.join(dota_path, "game", "bin", "win64", "resourcecompiler.exe")

    if not os.path.exists(COMPILER):
        print_status("Compiler not found", "error")
        return False

    if not os.path.exists(DOTA_CONTENT) and not download_compiler(dota_path):
        return False

    for config in FILE_CONFIGS.values():
        os.makedirs(os.path.join(DOTA_CONTENT, config['content_subdir']), exist_ok=True)
        os.makedirs(os.path.join(DOTA_GAME, config['game_subdir']), exist_ok=True)
    
    print_status("Initialization complete", "success")
    return True

def update_xml(png_name):
    xml_path = os.path.join(DOTA_CONTENT, "panorama", "images", "111.xml")
    xml_content = f"""<root> 
<Panel class="AddonLoadingRoot"> 
<Image id="gamemode" class="SeqImg" src="file://{{images}}/{png_name}" />
</Panel>
</root>"""
    with open(xml_path, 'w', encoding='utf-8') as f:
        f.write(xml_content)

def to_compiler_path(path):
    path = str(path)
    if IS_WINDOWS:
        return path
    return os.path.abspath(path)

def build_compiler_cmd(*args):
    prefix = [] if IS_WINDOWS else ["wine"]
    return prefix + [str(COMPILER)] + list(args)

def run_compiler(cmd):
    env = os.environ.copy()
    if not IS_WINDOWS:
        env.setdefault("WINEDEBUG", "-all")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=env)

def compile_direct(file_path):
    cmd = build_compiler_cmd("-f", to_compiler_path(file_path))
    try:
        result = run_compiler(cmd)
        output = (result.stdout or "") + (result.stderr or "")
        return result.returncode == 0, output
    except Exception as e:
        return False, str(e)

def compile_with_xml(content_dir):
    win_content_dir = to_compiler_path(content_dir)
    sep = "\\" if IS_WINDOWS else "/"
    pattern = f"{win_content_dir}{sep}*.*"
    cmd = build_compiler_cmd("-r", pattern)
    try:
        result = run_compiler(cmd)
        output = (result.stdout or "") + (result.stderr or "")
        return result.returncode == 0, output
    except Exception as e:
        return False, str(e)

def print_compiler_output(output):
    if not output or not output.strip():
        return
    if HAS_RICH:
        console.print(Panel(output.strip(), title="resourcecompiler.exe output", border_style="red", expand=False))
    else:
        print("--- resourcecompiler.exe output ---")
        print(output.strip())
        print("------------------------------------")

def process_file(file_path):
    ext = file_path.suffix[1:].lower()
    if ext not in FILE_CONFIGS:
        return False
    
    config = FILE_CONFIGS[ext]
    file_name = file_path.name
    file_stem = file_path.stem
    
    if HAS_RICH:
        console.print(f"Processing [#B486FF]{file_name}[/#B486FF][white]...[/white]", end=" ")
    else:
        print(f"Processing {file_name}...", end=" ")

    content_dir = os.path.join(DOTA_CONTENT, config['content_subdir'])
    game_dir = os.path.join(DOTA_GAME, config['game_subdir'])
    
    dest_file = os.path.join(content_dir, file_name)
    try:
        shutil.copy2(file_path, dest_file)
    except Exception as e:
        console.print("[red]Failed (copy)[/red]") if HAS_RICH else print("Failed (copy)")
        print_compiler_output(str(e))
        return False

    if config['compile_method'] == 'xml':
        update_xml(file_name)
        ok, compile_output = compile_with_xml(content_dir)
    else:
        ok, compile_output = compile_direct(dest_file)

    if not ok:
        console.print("[red]Failed (compile)[/red]") if HAS_RICH else print("Failed (compile)")
        print_compiler_output(compile_output)
        return False

    time.sleep(1)

    if ext == 'png':
        compiled_file = os.path.join(game_dir, f"{file_stem}_png.vtex_c")
        final_name = f"{file_stem}.vtex_c"
    else:
        compiled_file = os.path.join(game_dir, f"{file_stem}{config['output_ext']}")
        final_name = f"{file_stem}{config['output_ext']}"
    
    if not os.path.exists(compiled_file):
        console.print("[red]Failed (output not found)[/red]") if HAS_RICH else print("Failed (output not found)")
        print_compiler_output(compile_output)
        if not (compile_output and compile_output.strip()):
            if HAS_RICH:
                console.print(f"[dim]Expected file: {compiled_file}[/dim]")
            else:
                print(f"Expected file: {compiled_file}")
        return False
        
    final_output = OUTPUT_DIR / final_name
    
    try:
        if ext == 'png':
            final_game = os.path.join(game_dir, final_name)
            if os.path.exists(final_game):
                os.remove(final_game)
            os.rename(compiled_file, final_game)
            shutil.move(final_game, final_output)
        else:
            shutil.move(compiled_file, final_output)
    except Exception as e:
        console.print("[red]Failed (move)[/red]") if HAS_RICH else print("Failed (move)")
        print_compiler_output(str(e))
        return False

    try:
        os.remove(dest_file)
        os.remove(file_path)
    except:
        pass
    
    console.print("[green]✓[/green]") if HAS_RICH else print("Done")
    return True

def main():
    print_ascii_art()

    if not IS_WINDOWS and len(sys.argv) > 1 and sys.argv[1] == "--extract-workshop-tools":
        dota_path = find_dota_path()
        if not dota_path:
            print_status("Could not find Dota 2 installation", "error")
            input("\nPress Enter to exit...")
            return
        extract_workshop_tools(dota_path)
        input("\nPress Enter to exit...")
        return

    if not initialize_paths():
        input("\nPress Enter to exit...")
        return

    all_files = []
    for ext in FILE_CONFIGS.keys():
        all_files.extend(list(SCRIPT_DIR.glob(f"*.{ext}")))
    
    if not all_files:
        print_status("No supported files found", "warning")
        if HAS_RICH:
            console.print("\n[dim]Supported formats:[/dim] png, svg, css, js, xml, vpcf, mp3, wav, js, vsndevts")
        else:
            print("\nSupported formats: png, svg, css, js, xml, vpcf, mp3, wav, js, vsndevts")
        input("\nPress Enter to exit...")
        return

    if HAS_RICH:
        console.print(f"\nFound [cyan]{len(all_files)}[/cyan] files to process:\n")
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column(style="cyan")
        table.add_column(style="white")
        
        file_counts = {}
        for f in all_files:
            ext = f.suffix[1:].upper()
            file_counts[ext] = file_counts.get(ext, 0) + 1
        
        for ext, count in sorted(file_counts.items()):
            table.add_row(ext, f"{count} file{'s' if count > 1 else ''}")
        
        console.print(table)
        console.print()
    else:
        print(f"\nFound {len(all_files)} file(s) to process\n")
    
    success_count = 0
    fail_count = 0
    
    for file_path in all_files:
        if process_file(file_path):
            success_count += 1
        else:
            fail_count += 1

    if HAS_RICH:
        console.print()
        summary = f"[green]{success_count}[/green] files compiled successfully"
        if fail_count > 0:
            summary += f" • [red]{fail_count} failed[/red]"
        console.print(summary)
    else:
        print(f"\nCompleted: {success_count} successful, {fail_count} failed")

    if fail_count == 0 and success_count > 0:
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