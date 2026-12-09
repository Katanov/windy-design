"""Install the two bundled Codex skills, then initialize the Impeccable engine."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PACKAGE = Path(__file__).resolve().parent / "plugins" / "codex"
NAMES = ("impeccable", "windy-design")
VISUAL_CHECK_HEADING = "## Визуальная проверка макетов и реализации"


def skill_name(folder):
    document = folder / "SKILL.md"
    if not document.is_file():
        return None
    parts = document.read_text(encoding="utf-8").split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        return None
    match = re.search(r"^name:\s*[\"']?([a-z0-9-]+)[\"']?\s*$", parts[1], re.M)
    return match.group(1) if match else None


def fingerprint(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


def identify_existing(name, target, source):
    if skill_name(target) != name:
        raise ValueError(f"{target}: имя занято другой папкой. Содержимое сохранено.")
    if name == "windy-design" and fingerprint(target) != fingerprint(source):
        raise ValueError(f"{target}: найдена другая версия Windy Design. "
                         "Сохраните её отдельно перед заменой или используйте другую область установки.")
    if name == "impeccable":
        for relative in ("reference/critique.md", "reference/ios.md", "reference/android.md",
                         "scripts/impeccable", "scripts/impeccable.cmd"):
            if not (target / relative).is_file():
                raise ValueError(f"{target}: установленная копия Impeccable неполна. "
                                 f"Отсутствует {relative}. Сохраните её отдельно перед заменой.")


def add_visual_check_to_existing(skill):
    source = (PACKAGE / "skills/impeccable/SKILL.md").read_text(encoding="utf-8")
    start = source.index(VISUAL_CHECK_HEADING + "\n")
    rule = source[start:source.index("\n## ", start)].strip()
    document = (skill / "SKILL.md").resolve(strict=True)
    original = document.read_bytes()
    newline = "\r\n" if b"\r\n" in original else "\n"
    text = original.decode("utf-8").replace("\r\n", "\n")
    if rule in text:
        return
    if VISUAL_CHECK_HEADING in text.splitlines():
        raise ValueError(f"{document}: раздел визуальной проверки изменён локально. "
                         "Установите плагин Windy Design, чтобы использовать командную версию.")
    before, heading, after = text.partition("\n## Setup\n")
    if heading:
        updated = before + "\n" + rule + "\n" + heading + after
    else:
        updated = text.rstrip("\n") + "\n\n" + rule + "\n"
    with tempfile.TemporaryDirectory(dir=document.parent) as tmp:
        staged = Path(tmp) / "SKILL.md"
        staged.write_bytes(updated.replace("\n", newline).encode("utf-8"))
        shutil.copymode(document, staged)
        if document.read_bytes() != original:
            raise ValueError(f"{document}: файл изменился во время установки. Повторите команду.")
        os.replace(staged, document)
    print(f"Добавлено правило визуальной проверки: {document}")


def install(destination=None):
    roots = [destination] if destination else [
        Path.home() / ".agents" / "skills",
        Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "skills",
    ]
    install_root = roots[0]
    targets = {}
    pending = []
    for name in NAMES:
        source = PACKAGE / "skills" / name
        if skill_name(source) != name:
            raise ValueError(f"В архиве отсутствует корректный скилл {name}. Распакуйте пакет целиком.")
        candidates = [root / name for root in roots]
        existing = next((p for p in candidates if p.exists() or p.is_symlink()), None)
        if existing is not None:
            identify_existing(name, existing, source)
            targets[name] = existing
            print(f"Уже установлен: {name} ({existing})")
        else:
            targets[name] = candidates[0]
            pending.append(name)

    if "impeccable" not in pending:
        add_visual_check_to_existing(targets["impeccable"])
    if pending:
        install_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".windy-install-", dir=install_root) as tmp:
            for name in pending:
                staged = Path(tmp) / name
                shutil.copytree(PACKAGE / "skills" / name, staged)
                if name == "impeccable":
                    launcher = staged / "scripts" / "impeccable"
                    launcher.chmod(launcher.stat().st_mode | 0o111)
                identify_existing(name, staged, PACKAGE / "skills" / name)
            for name in pending:
                target = targets[name]
                try:
                    (Path(tmp) / name).rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
                    identify_existing(name, target, PACKAGE / "skills" / name)
                print(f"Установлен: {name} ({target})")
    return targets["impeccable"]


def initialize_engine(skill):
    folder = skill / "scripts"
    if os.name == "nt":
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "impeccable.cmd engine-probe"]
    else:
        command = ["/bin/sh", str(folder / "impeccable"), "engine-probe"]
    result = subprocess.run(command, cwd=folder, stdout=subprocess.PIPE,
                            text=True, timeout=180, check=True)
    if not result.stdout.strip().startswith("impeccable-engine "):
        raise ValueError("Impeccable не подтвердил готовность движка.")
    print(result.stdout.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path,
                        help="Отдельный каталог skills, например каталог конкретного проекта")
    args = parser.parse_args()
    try:
        skill = install(args.destination.expanduser().resolve() if args.destination else None)
    except (OSError, ValueError) as error:
        print(f"Установка не завершена. {error}", file=sys.stderr)
        return 1
    try:
        initialize_engine(skill)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Оба скилла установлены. Движок Impeccable не подтвердил готовность: {error}. "
              "Проверьте доступ к официальным загрузкам Impeccable и повторите эту команду.",
              file=sys.stderr)
        return 2
    print("Оба скилла готовы. Открой в Figma свой рабочий файл в пространстве компании Windy. Вызови в Codex $windy-design и пришли ссылку на страницу, где будем собирать макеты.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
