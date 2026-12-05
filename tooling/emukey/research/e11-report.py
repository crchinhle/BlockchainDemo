#!/usr/bin/env python3
"""E11 Slither static analysis report generator (Python standard library only).

Reads <OutDir>/raw/slither.json (and optional environment.json / raw/slither-mutant.json)
and writes:
  - <OutDir>/analysis/e11-findings.csv
  - <OutDir>/analysis/e11-summary.csv
  - <OutDir>/analysis/e11-report.md
"""

import collections
import csv
import json
import re
import sys
from pathlib import Path

IMPACT_ORDER = ["High", "Medium", "Low", "Informational", "Optimization"]
CONFIDENCE_ORDER = ["High", "Medium", "Low"]

FINDINGS_FIELDS = [
    "id",
    "detector",
    "impact",
    "confidence",
    "contract",
    "function",
    "source_lines",
    "description",
    "assessment",
    "rationale",
]


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def normalize_one_line(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def dedupe_preserve(items):
    seen = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def format_line_ranges(lines) -> str:
    nums = sorted({int(x) for x in lines if isinstance(x, int)})
    if not nums:
        return ""
    ranges = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = n
    ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return "; ".join(ranges)


def extract_element_metadata(elements):
    contracts = []
    functions = []
    line_groups = []
    non_dep_lines = []
    all_lines = []

    for el in elements or []:
        if not isinstance(el, dict):
            continue
        el_type = el.get("type")
        el_name = el.get("name") or ""
        tsf = el.get("type_specific_fields") or {}

        if el_type == "contract" and el_name:
            contracts.append(el_name)
        elif el_type == "function":
            sig = tsf.get("signature") or el_name
            if sig:
                functions.append(sig)

        parent = tsf.get("parent")
        depth = 0
        while isinstance(parent, dict) and depth < 10:
            p_type = parent.get("type")
            p_name = parent.get("name") or ""
            p_tsf = parent.get("type_specific_fields") or {}
            if p_type == "contract" and p_name:
                contracts.append(p_name)
            elif p_type == "function":
                p_sig = p_tsf.get("signature") or p_name
                if p_sig:
                    functions.append(p_sig)
            parent = p_tsf.get("parent")
            depth += 1

        sm = el.get("source_mapping") or {}
        el_lines = sm.get("lines") or []
        if isinstance(el_lines, list) and el_lines:
            all_lines.extend(el_lines)
            if not sm.get("is_dependency", False):
                non_dep_lines.extend(el_lines)
            rng = format_line_ranges(el_lines)
            if rng:
                line_groups.append(rng)

    chosen_lines = non_dep_lines if non_dep_lines else all_lines
    source_lines = format_line_ranges(chosen_lines) if chosen_lines else "; ".join(dedupe_preserve(line_groups))

    return (
        "; ".join(dedupe_preserve(contracts)),
        "; ".join(dedupe_preserve(functions)),
        source_lines,
    )


def sort_key_detector(item):
    impact = item.get("impact") or ""
    confidence = item.get("confidence") or ""
    impact_rank = IMPACT_ORDER.index(impact) if impact in IMPACT_ORDER else len(IMPACT_ORDER)
    conf_rank = CONFIDENCE_ORDER.index(confidence) if confidence in CONFIDENCE_ORDER else len(CONFIDENCE_ORDER)
    return (
        impact_rank,
        conf_rank,
        item.get("detector") or "",
        item.get("contract") or "",
        item.get("function") or "",
        item.get("source_lines") or "",
        item.get("description") or "",
    )


def parse_slither_detectors(slither_data, id_prefix="E11"):
    if not isinstance(slither_data, dict) or slither_data.get("success") is not True:
        err = slither_data.get("error") if isinstance(slither_data, dict) else "invalid JSON root"
        raise ValueError(f"Slither JSON does not indicate success=true: {err}")

    raw_detectors = (slither_data.get("results") or {}).get("detectors") or []
    records = []
    for det in raw_detectors:
        if not isinstance(det, dict):
            continue
        contract, function, source_lines = extract_element_metadata(det.get("elements") or [])
        records.append(
            {
                "detector": str(det.get("check") or ""),
                "impact": str(det.get("impact") or ""),
                "confidence": str(det.get("confidence") or ""),
                "contract": contract,
                "function": function,
                "source_lines": source_lines,
                "description": normalize_one_line(det.get("description") or ""),
                "assessment": "",
                "rationale": "",
            }
        )

    records.sort(key=sort_key_detector)
    for idx, rec in enumerate(records, start=1):
        rec["id"] = f"{id_prefix}-{idx:03d}"
    return records


def build_summary_matrix(records):
    counts = collections.Counter((r["impact"], r["confidence"]) for r in records)
    extra_impacts = sorted({r["impact"] for r in records if r["impact"] not in IMPACT_ORDER})
    extra_confs = sorted({r["confidence"] for r in records if r["confidence"] not in CONFIDENCE_ORDER})

    impacts = IMPACT_ORDER + extra_impacts
    confidences = CONFIDENCE_ORDER + extra_confs

    rows = []
    totals = {c: 0 for c in confidences}
    grand_total = 0

    for imp in impacts:
        row = {"impact": imp}
        row_total = 0
        for conf in confidences:
            n = counts.get((imp, conf), 0)
            row[conf] = n
            totals[conf] += n
            row_total += n
        row["total"] = row_total
        grand_total += row_total
        rows.append(row)

    total_row = {"impact": "Total"}
    for conf in confidences:
        total_row[conf] = totals[conf]
    total_row["total"] = grand_total
    rows.append(total_row)

    fields = ["impact"] + confidences + ["total"]
    return fields, rows


def md_escape(value: str) -> str:
    return normalize_one_line(value).replace("|", "\\|")


def write_csv(path: Path, fieldnames, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def render_markdown_report(records, summary_fields, summary_rows, env_data, mutant_records, has_human_summary):
    lines = []
    lines.append("# E11 Static Analysis Report (Slither)")
    lines.append("")

    if env_data:
        comp = env_data.get("compilerConfig") or {}
        primary = (env_data.get("contracts") or {}).get("primary") or {}
        lines.append("## Metadata")
        lines.append("")
        lines.append(f"- Primary contract: `{primary.get('path', 'EmuKey/backend/contracts/solidity/ResearchLicenseRegistryV2.sol')}`")
        if primary.get("sha256"):
            lines.append(f"- Primary contract SHA-256: `{primary['sha256']}`")
        if env_data.get("slitherVersion"):
            lines.append(f"- Slither version: `{env_data['slitherVersion']}`")
        if comp.get("resolvedSolcVersion") or comp.get("targetSolcVersion"):
            lines.append(
                f"- solc version: `{comp.get('resolvedSolcVersion') or comp.get('targetSolcVersion')}` "
                f"(method: `{comp.get('solcMethod', 'unknown')}`)"
            )
        lines.append(
            f"- Compiler settings: optimizer=`{comp.get('optimizerEnabled')}`, "
            f"runs=`{comp.get('optimizerRuns')}`, viaIR=`{comp.get('viaIR')}`, "
            f"evmVersion=`{comp.get('evmVersion', 'solc-default')}`"
        )
        if has_human_summary:
            lines.append("- Human summary printer output: `../raw/printers-human-summary.txt`")
        lines.append("")

    lines.append("## Summary (Impact × Confidence)")
    lines.append("")
    lines.append("| " + " | ".join(summary_fields) + " |")
    lines.append("| " + " | ".join(["---"] * len(summary_fields)) + " |")
    for row in summary_rows:
        lines.append("| " + " | ".join(str(row[f]) for f in summary_fields) + " |")
    lines.append("")

    detector_counts = collections.Counter((r["detector"], r["impact"], r["confidence"]) for r in records)
    lines.append("## Findings by Detector")
    lines.append("")
    if detector_counts:
        lines.append("| detector | impact | confidence | count |")
        lines.append("| --- | --- | --- | --- |")
        ordered_det = sorted(
            detector_counts.items(),
            key=lambda kv: (
                IMPACT_ORDER.index(kv[0][1]) if kv[0][1] in IMPACT_ORDER else len(IMPACT_ORDER),
                CONFIDENCE_ORDER.index(kv[0][2]) if kv[0][2] in CONFIDENCE_ORDER else len(CONFIDENCE_ORDER),
                kv[0][0],
            ),
        )
        for (det, imp, conf), cnt in ordered_det:
            lines.append(f"| `{md_escape(det)}` | {md_escape(imp)} | {md_escape(conf)} | {cnt} |")
    else:
        lines.append("No findings reported by Slither.")
    lines.append("")

    lines.append("## Findings List (Assessment Pending Manual Code Review)")
    lines.append("")
    if records:
        lines.append("| id | detector | impact | confidence | contract | function | source_lines | description | assessment | rationale |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for r in records:
            lines.append(
                "| "
                + " | ".join(
                    [
                        md_escape(r["id"]),
                        f"`{md_escape(r['detector'])}`",
                        md_escape(r["impact"]),
                        md_escape(r["confidence"]),
                        md_escape(r["contract"]),
                        md_escape(r["function"]),
                        md_escape(r["source_lines"]),
                        md_escape(r["description"]),
                        md_escape(r["assessment"]),
                        md_escape(r["rationale"]),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No findings reported for `ResearchLicenseRegistryV2.sol`.")
    lines.append("")

    if mutant_records is not None:
        lines.append("## Control / Reference Fixture (NOT Primary Evaluation Target)")
        lines.append("")
        lines.append(
            "> Note: `tests/emukey/research/fixtures/MutantRegistryNoCap.sol` is an E05 mutation "
            "control fixture (with the device-cap check removed) and is **NOT** the primary evaluation target."
        )
        lines.append("")
        m_fields, m_rows = build_summary_matrix(mutant_records)
        lines.append("| " + " | ".join(m_fields) + " |")
        lines.append("| " + " | ".join(["---"] * len(m_fields)) + " |")
        for row in m_rows:
            lines.append("| " + " | ".join(str(row[f]) for f in m_fields) + " |")
        lines.append("")

        primary_det = collections.Counter(r["detector"] for r in records)
        mutant_det = collections.Counter(r["detector"] for r in mutant_records)
        all_dets = sorted(set(primary_det) | set(mutant_det))
        if all_dets:
            lines.append("### Detector Count Comparison (Primary vs Mutant Control)")
            lines.append("")
            lines.append("| detector | ResearchLicenseRegistryV2 | MutantRegistryNoCap (control) |")
            lines.append("| --- | --- | --- |")
            for det in all_dets:
                lines.append(f"| `{md_escape(det)}` | {primary_det.get(det, 0)} | {mutant_det.get(det, 0)} |")
            lines.append("")

    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) != 2:
        print("Usage: python tooling/emukey/research/e11-report.py <OutDir>", file=sys.stderr)
        return 2

    out_dir = Path(argv[1]).resolve()
    raw_dir = out_dir / "raw"
    analysis_dir = out_dir / "analysis"
    slither_json_path = raw_dir / "slither.json"

    if not slither_json_path.is_file():
        print(f"ERROR: Missing Slither JSON input: {slither_json_path}", file=sys.stderr)
        return 1

    try:
        slither_data = read_json(slither_json_path)
        records = parse_slither_detectors(slither_data, id_prefix="E11")
    except Exception as exc:
        print(f"ERROR: Failed to parse {slither_json_path}: {exc}", file=sys.stderr)
        return 1

    env_data = None
    env_path = out_dir / "environment.json"
    if env_path.is_file():
        try:
            env_data = read_json(env_path)
        except Exception:
            env_data = None

    mutant_records = None
    mutant_json_path = raw_dir / "slither-mutant.json"
    if mutant_json_path.is_file():
        try:
            mutant_data = read_json(mutant_json_path)
            mutant_records = parse_slither_detectors(mutant_data, id_prefix="E11M")
        except Exception as exc:
            print(f"WARNING: Could not parse control fixture {mutant_json_path}: {exc}", file=sys.stderr)

    analysis_dir.mkdir(parents=True, exist_ok=True)

    summary_fields, summary_rows = build_summary_matrix(records)
    write_csv(analysis_dir / "e11-findings.csv", FINDINGS_FIELDS, records)
    write_csv(analysis_dir / "e11-summary.csv", summary_fields, summary_rows)

    has_human_summary = (raw_dir / "printers-human-summary.txt").is_file()
    report_md = render_markdown_report(
        records=records,
        summary_fields=summary_fields,
        summary_rows=summary_rows,
        env_data=env_data,
        mutant_records=mutant_records,
        has_human_summary=has_human_summary,
    )
    (analysis_dir / "e11-report.md").write_text(report_md, encoding="utf-8")

    print(f"E11_REPORT OK findings={len(records)} outDir={analysis_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
