"""Targeted domain mutation testing harness for financial.py and utility.py.

Runs each mutant inside an isolated temporary directory copy of `backend/app` so the
workspace source tree is NEVER modified. Reports exact killed/survived counts and score.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BACKEND_ROOT = Path(__file__).resolve().parents[2]

MUTANTS = [
    {
        "id": "M01_allow_nan_inf",
        "file": "app/domain/negotiation/financial.py",
        "old": "if not dec.is_finite():",
        "new": "if False:",
    },
    {
        "id": "M02_allow_zero_unit_price",
        "file": "app/domain/negotiation/financial.py",
        "old": 'if u_price <= Decimal("0"):',
        "new": 'if u_price < Decimal("0"):',
    },
    {
        "id": "M03_allow_zero_quantity",
        "file": "app/domain/negotiation/financial.py",
        "old": 'if qty <= Decimal("0"):',
        "new": 'if qty < Decimal("0"):',
    },
    {
        "id": "M04_skip_total_price_mismatch",
        "file": "app/domain/negotiation/financial.py",
        "old": "if abs(claimed - grand) > TOTAL_TOLERANCE:",
        "new": "if False:",
    },
    {
        "id": "M05_skip_currency_mismatch_align",
        "file": "app/domain/negotiation/financial.py",
        "old": "if conversion_rate is None:",
        "new": "if False:",
    },
    {
        "id": "M06_flip_discount_math",
        "file": "app/domain/negotiation/financial.py",
        "old": "net = quantize_money(gross - discount_amt)",
        "new": "net = quantize_money(gross + discount_amt)",
    },
    {
        "id": "M07_weaken_hard_min_bound",
        "file": "app/domain/negotiation/utility.py",
        "old": "if num_val < hard_min_dec:",
        "new": "if num_val <= hard_min_dec:",
    },
    {
        "id": "M08_bypass_hard_max_bound",
        "file": "app/domain/negotiation/utility.py",
        "old": "if num_val > hard_max_dec:",
        "new": "if False:",
    },
    {
        "id": "M09_skip_currency_check_offer",
        "file": "app/domain/negotiation/utility.py",
        "old": "if offer_curr != expected_curr:",
        "new": "if False:",
    },
    {
        "id": "M10_allow_zero_price_offer",
        "file": "app/domain/negotiation/utility.py",
        "old": 'if issue.issue_key in ("price", "unit_price", "total_price") and num_val <= ZERO:',
        "new": "if False:",
    },
    {
        "id": "M11_bypass_org_max_discount",
        "file": "app/domain/negotiation/utility.py",
        "old": "if max_disc_dec is not None and discount_pct > max_disc_dec:",
        "new": "if False:",
    },
    {
        "id": "M12_invert_zopa_buyer_overlap",
        "file": "app/domain/negotiation/zopa.py",
        "old": "exists = our_res >= cp_res",
        "new": "exists = our_res > cp_res",
    },
]


def run_mutations() -> dict:
    results = []
    killed = 0
    survived = 0

    for mutant in MUTANTS:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            shutil.copytree(BACKEND_ROOT / "app", tmp_root / "app")
            target = tmp_root / mutant["file"]
            src = target.read_text(encoding="utf-8")
            assert mutant["old"] in src, f"Pattern not found for {mutant['id']}"
            target.write_text(src.replace(mutant["old"], mutant["new"], 1), encoding="utf-8")

            env = os.environ.copy()
            env["PYTHONPATH"] = str(tmp_root)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    str(BACKEND_ROOT / "tests" / "unit" / "test_m3_negotiation_engine.py"),
                    str(BACKEND_ROOT / "tests" / "unit" / "test_phase2_financial_and_invariants.py"),
                    str(BACKEND_ROOT / "tests" / "unit" / "test_phase3_property_invariants.py"),
                    "-q",
                    "-x",
                    "--no-header",
                    "-o",
                    "pythonpath=",
                ],
                cwd=str(tmp_root),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            status = "KILLED" if proc.returncode != 0 else "SURVIVED"
            if status == "KILLED":
                killed += 1
            else:
                survived += 1
            results.append({"id": mutant["id"], "file": mutant["file"], "status": status})

    score = round((killed / len(MUTANTS)) * 100.0, 2)
    return {
        "total_mutants": len(MUTANTS),
        "killed": killed,
        "survived": survived,
        "mutation_score_pct": score,
        "details": results,
    }


if __name__ == "__main__":
    print(json.dumps(run_mutations(), indent=2))
