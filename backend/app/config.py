"""Runtime configuration and path resolution for CodeTrace."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "CodeTrace"
APP_VERSION = "0.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
META_BEGIN = "---codetrace-meta---"
META_END = "---/codetrace-meta---"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_base_dir() -> Path:
    """The folder that travels with the application.

    Frozen build: the directory containing the exe. Source build: the project root.
    Both portable Git and the portable `data/` live here.
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def find_git() -> str:
    """Locate git. A git bundled inside the app folder wins, so a copied folder is self-contained."""
    candidates: list[Path] = []
    base = app_base_dir()
    # 随文件夹携带的 Git（跨设备搬走后不需要安装 Git，也不依赖 PATH）。
    for relative in (
        ("portable", "git", "cmd", "git.exe"),
        ("portable", "git", "mingw64", "bin", "git.exe"),
        ("runtime", "git", "cmd", "git.exe"),
        ("runtime", "git", "mingw64", "bin", "git.exe"),
    ):
        candidates.append(base.joinpath(*relative))
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(env_name)
        if root:
            candidates.append(Path(root) / "Git" / "cmd" / "git.exe")
            candidates.append(Path(root) / "Git" / "bin" / "git.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        local_root = Path(local)
        candidates.append(local_root / "Programs" / "Git" / "cmd" / "git.exe")
        # WorkBuddy 自带的 PortableGit 不在 PATH 中，而且实际路径带版本号。
        workbuddy_git = local_root / "Programs" / "WorkBuddy"
        candidates.append(workbuddy_git / "resources" / "vendor" / "PortableGit" / "cmd" / "git.exe")
        candidates.extend(
            workbuddy_git.glob("versions/*/resources/vendor/PortableGit/cmd/git.exe")
        )
        candidates.extend(
            workbuddy_git.glob("versions/*/resources/vendor/PortableGit/mingw64/bin/git.exe")
        )
    candidates.extend(
        Path.home().glob(".workbuddy/binaries/PortableGit/versions/*/bin/git.exe")
    )
    candidates.extend(
        Path.home().glob(".workbuddy/binaries/PortableGit/versions/*/mingw64/bin/git.exe")
    )
    home = Path.home()
    candidates.append(home / "scoop" / "apps" / "git" / "current" / "cmd" / "git.exe")
    candidates.append(home / ".local" / "bin" / "git.exe")
    candidates.extend(
        [
            Path("/usr/bin/git"),
            Path("/usr/local/bin/git"),
            Path("/opt/homebrew/bin/git"),
        ]
    )
    found = shutil.which("git")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return "git"


def _bundle_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else Path(__file__).resolve().parent


def resolve_data_dir() -> Path:
    override = os.environ.get("CODETRACE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if is_frozen():
        # Portable mode: if a data/ directory sits beside the exe, use it.
        portable = app_base_dir() / "data"
        if portable.exists():
            return portable
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / APP_NAME / "data"
        return Path.home() / f".{APP_NAME.lower()}" / "data"
    return app_base_dir() / "data"


@dataclass(slots=True)
class Settings:
    data_dir: Path = field(default_factory=resolve_data_dir)
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    auto_open_browser: bool = True

    @property
    def repo_dir(self) -> Path:
        return self.data_dir / "submissions-repo"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def testdata_dir(self) -> Path:
        return self.data_dir / "testdata"

    @property
    def db_path(self) -> Path:
        return self.index_dir / "index.sqlite"

    @property
    def static_dir(self) -> Path:
        return _bundle_dir() / "static"

    @property
    def portable(self) -> bool:
        return is_frozen() and self.data_dir.parent == Path(sys.executable).resolve().parent

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.repo_dir,
            self.index_dir,
            self.cache_dir,
            self.testdata_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
