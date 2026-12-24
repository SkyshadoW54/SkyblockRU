# -*- coding: utf-8 -*-
"""
На какой видеокарте шла игра — запуск за запуском, по её же логам.

Беда, ради которой написано (24.12). Игрок: «40–50 FPS в лобби, хотя ПК не слабый, может,
мод нагружает». Мод ни при чём: 10.12 ноутбук сменил режим видеокарты, экран оказался
подключён к встроенной Intel, и с 12.12 игра шла на ней вместо RTX 5060 — 40 FPS вместо
165 в одной и той же сцене. Строка «Using graphics device» лежала в логе две недели.

    python tools/gpu_log.py          последние запуски инстанса и вывод
    python tools/gpu_log.py --all    все запуски

`report.py` зовёт `brief()` и показывает беду первой.
"""
from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

LOGS = Path("C:/MultiMC/instances/26.2/.minecraft/logs")
DEVICE = re.compile(r"(?:Using graphics device|OpenGL Renderer): ([^\r\n]+)")
# ⚠️ Встроенные: «Radeon 780M Graphics» — тоже встроенная, а «Radeon RX 7600» — нет.
BUILT_IN = re.compile(r"\bIntel\b(?!.*\bArc\b)|Radeon(?:\(TM\))? (?:\d{3}M |Vega \d+ )?Graphics|llvmpipe", re.I)
RECENT = 12


def device_of(path: Path) -> str:
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(path, "rt", encoding="utf-8", errors="replace") as log:
            for line in log:
                found = DEVICE.search(line)
                if found:
                    return found[1].split("/PCIe")[0].split(" (")[0].strip() if "Intel(R)" not in found[1] \
                        else found[1].rsplit(" (", 1)[0].strip()
    except OSError:
        pass
    return ""


def runs(limit: int | None = RECENT) -> list[tuple[str, str]]:
    """(какой запуск, видеокарта) — от старых к новым."""
    files = sorted(LOGS.glob("*.log.gz"), key=lambda p: p.stat().st_mtime) + [LOGS / "latest.log"]
    found = [(p.name.removesuffix(".log.gz"), device_of(p)) for p in files[-limit if limit else 0:] if p.exists()]
    return [(name, device) for name, device in found if device]


def brief(history: list[tuple[str, str]] | None = None) -> str:
    """Одна строка беды либо пусто: последний запуск на встроенной, а раньше была обычная."""
    history = runs() if history is None else history
    if not history or not BUILT_IN.search(history[-1][1]):
        return ""
    better = [(name, device) for name, device in history if not BUILT_IN.search(device)]
    if not better:
        return ""
    return (f"игра шла на встроенной видеокарте «{history[-1][1]}», а в запуске {better[-1][0]} была "
            f"«{better[-1][1]}» — FPS режет это, а не мод (notes/engine.md, 24.12)")


def selftest() -> int:
    intel, nvidia = "Intel(R) RaptorLake-S Mobile Graphics Controller", "NVIDIA GeForce RTX 5060 Laptop GPU"
    cases = [([("1", nvidia), ("2", intel)], True), ([("1", intel), ("2", nvidia)], False),
             ([("1", intel), ("2", intel)], False), ([], False),
             ([("1", nvidia), ("2", "AMD Radeon(TM) Graphics")], True),
             ([("1", nvidia), ("2", "AMD Radeon RX 7600")], False),
             ([("1", nvidia), ("2", "Intel(R) Arc(TM) A750 Graphics")], False)]
    return sum(bool(brief(history)) != want for history, want in cases)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if selftest():
        print("СЛОМАНО: признак встроенной видеокарты не прошёл свои же случаи")
        return 1
    history = runs(None if "--all" in sys.argv else RECENT)
    for name, device in history:
        print(f"   {name:16} {device}")
    print(brief(history) or "беды нет: последний запуск не на встроенной видеокарте, либо другой не было")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
