from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


# Bảng điểm Đúng/Sai chuẩn GDPT 2018 (không cộng đều) khi câu có 4 ý và tối đa 1.0 điểm
DEFAULT_TF_4_LADDER = {
    0: 0.0,
    1: 0.1,
    2: 0.25,
    3: 0.5,
    4: 1.0,
}

# Mẫu nhận diện các biểu thức toán / dạng tương đương chưa có quy tắc quy đổi tự động
EQUIVALENT_OR_EXPRESSION_RE = re.compile(
    r"(?:/|\\frac|sqrt|√|\^|\bpi\b|π|%|\bdeg\b|°|[a-zA-Z]{1,})",
    re.IGNORECASE,
)


def _normalize_decimal_token(raw: str, allow_comma_decimal: bool = True) -> Decimal | None:
    s = raw.strip().replace(" ", "")
    if not s:
        return None
    if allow_comma_decimal and "," in s and "." not in s:
        s = s.replace(",", ".")
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def grade_objective_answers(
    rubric: dict[str, Any],
    student_answers: dict[str, Any],
) -> dict[str, Any]:
    """
    Chấm tự động bằng code (0 tốn token AI) cho:
    1. Trắc nghiệm nhiều lựa chọn (MCQ): áp đúng trọng số từng câu.
    2. Đúng/Sai (TRUE_FALSE): hỗ trợ mức điểm không cộng đều theo quy định của đề (vd: 0.1 / 0.25 / 0.5 / 1.0)
       hoặc cộng đều nếu đề khai báo scoring_rule = 'equal'.
    3. Trả lời ngắn / Đáp số trực tiếp (SHORT_ANSWER):
       - So khớp đáp án và danh sách biến thể giáo viên đã duyệt.
       - Nếu học sinh nhập dạng tương đương chưa có quy tắc (ví dụ phân số 1/2 khi đáp án là 0,5 mà chưa duyệt,
         căn thức, kèm đơn vị chữ...) -> đưa vào CAN_XEM_LAI, TUYỆT ĐỐI không tự trừ điểm thành 0!
    """
    questions: list[dict[str, Any]] = rubric.get("questions") or []
    q_results: dict[str, Any] = {}
    review_items: list[dict[str, Any]] = []
    earned_total = 0.0
    has_ungraded_or_review = False

    for q in questions:
        qid = str(q.get("id") or q.get("code") or "")
        if not qid:
            continue
        qtype = str(q.get("type", "MCQ")).upper()
        max_points = float(q.get("max_points", 0.25))
        label = q.get("label") or qid
        raw_ans = student_answers.get(qid)

        if qtype == "MCQ":
            correct_opt = str(q.get("correct_answer", "")).strip().upper()
            student_opt = str(raw_ans or "").strip().upper()
            if not student_opt:
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "MCQ",
                    "status": "BO_TRONG_RO_RANG",
                    "student_answer": "",
                    "correct_answer": correct_opt,
                    "score": 0.0,
                    "max_points": max_points,
                    "is_correct": False,
                    "note": "Bỏ trống lựa chọn",
                }
            elif student_opt not in ("A", "B", "C", "D"):
                has_ungraded_or_review = True
                review_items.append(
                    {
                        "question_id": qid,
                        "reason_code": "AMBIGUOUS_MCQ_INPUT",
                        "detail": f"{label}: Ký hiệu lựa chọn '{student_opt}' không thuộc A/B/C/D — cần giáo viên xem lại.",
                    }
                )
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "MCQ",
                    "status": "CAN_XEM_LAI",
                    "student_answer": student_opt,
                    "correct_answer": correct_opt,
                    "score": None,
                    "max_points": max_points,
                    "is_correct": None,
                    "note": "Lựa chọn mơ hồ — chuyển Cần xem lại",
                }
            else:
                ok = student_opt == correct_opt
                pts = max_points if ok else 0.0
                earned_total += pts
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "MCQ",
                    "status": "DA_CHAM",
                    "student_answer": student_opt,
                    "correct_answer": correct_opt,
                    "score": round(pts, 4),
                    "max_points": max_points,
                    "is_correct": ok,
                    "note": "Đúng" if ok else f"Sai (Đáp án đúng: {correct_opt})",
                }

        elif qtype == "TRUE_FALSE":
            # sub_answers: {"a": "D", "b": "S", "c": "D", "d": "S"} hoặc True/False
            sub_keys: dict[str, str] = q.get("sub_answers") or {}
            student_subs: dict[str, Any] = raw_ans if isinstance(raw_ans, dict) else {}
            sub_details: dict[str, Any] = {}
            correct_count = 0
            blank_count = 0
            ambiguous_sub = False

            def _norm_tf(v: Any) -> str:
                s = str(v or "").strip().upper()
                if s in ("D", "Đ", "DUNG", "ĐÚNG", "T", "TRUE", "1"):
                    return "D"
                if s in ("S", "SAI", "F", "FALSE", "0"):
                    return "S"
                if s == "":
                    return ""
                return "?"

            for sub_code, expected_raw in sub_keys.items():
                exp = _norm_tf(expected_raw)
                got = _norm_tf(student_subs.get(sub_code, ""))
                if got == "":
                    blank_count += 1
                    sub_details[sub_code] = {
                        "student": "",
                        "expected": exp,
                        "is_correct": False,
                        "status": "BO_TRONG",
                    }
                elif got == "?":
                    ambiguous_sub = True
                    sub_details[sub_code] = {
                        "student": str(student_subs.get(sub_code)),
                        "expected": exp,
                        "is_correct": None,
                        "status": "CAN_XEM_LAI",
                    }
                else:
                    ok = got == exp
                    if ok:
                        correct_count += 1
                    sub_details[sub_code] = {
                        "student": got,
                        "expected": exp,
                        "is_correct": ok,
                        "status": "DA_CHAM",
                    }

            if ambiguous_sub:
                has_ungraded_or_review = True
                review_items.append(
                    {
                        "question_id": qid,
                        "reason_code": "AMBIGUOUS_TF_INPUT",
                        "detail": f"{label}: Có ý Đúng/Sai ký hiệu không rõ — chuyển Cần xem lại.",
                    }
                )
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "TRUE_FALSE",
                    "status": "CAN_XEM_LAI",
                    "sub_details": sub_details,
                    "score": None,
                    "max_points": max_points,
                    "note": "Ký hiệu Đúng/Sai mơ hồ — Cần xem lại",
                }
            elif blank_count == len(sub_keys) and len(sub_keys) > 0:
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "TRUE_FALSE",
                    "status": "BO_TRONG_RO_RANG",
                    "sub_details": sub_details,
                    "correct_count": 0,
                    "score": 0.0,
                    "max_points": max_points,
                    "note": "Bỏ trống toàn bộ các ý",
                }
            else:
                scoring_rule = str(q.get("scoring_rule", "gdpt2018_non_uniform")).lower()
                custom_ladder: dict[str, float] | None = q.get("score_by_correct_count")
                total_subs = max(len(sub_keys), 1)

                if custom_ladder is not None:
                    pts = float(custom_ladder.get(str(correct_count), 0.0))
                elif scoring_rule == "equal":
                    pts = (correct_count / total_subs) * max_points
                else:
                    # Mặc định thang không cộng đều chuẩn GDPT 2018 (tỉ lệ theo max_points / 1.0)
                    base = DEFAULT_TF_4_LADDER.get(correct_count, (correct_count / total_subs))
                    pts = base * max_points

                pts = round(pts, 4)
                earned_total += pts
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "TRUE_FALSE",
                    "status": "DA_CHAM",
                    "sub_details": sub_details,
                    "correct_count": correct_count,
                    "total_subs": total_subs,
                    "score": pts,
                    "max_points": max_points,
                    "note": f"Đúng {correct_count}/{total_subs} ý ({pts}/{max_points} đ)",
                }

        elif qtype == "SHORT_ANSWER":
            student_str = str(raw_ans if raw_ans is not None else "").strip()
            accepted_list = [str(x).strip() for x in (q.get("accepted_answers") or []) if str(x).strip()]
            primary_key = str(q.get("correct_answer", "")).strip()
            if primary_key and primary_key not in accepted_list:
                accepted_list.insert(0, primary_key)
            allow_comma_decimal = bool(q.get("allow_comma_decimal", True))

            if not student_str:
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "SHORT_ANSWER",
                    "status": "BO_TRONG_RO_RANG",
                    "student_answer": "",
                    "correct_answer": primary_key,
                    "score": 0.0,
                    "max_points": max_points,
                    "is_correct": False,
                    "note": "Bỏ trống đáp số",
                }
                continue

            # 1) Khớp chuỗi trực tiếp với danh sách đáp án đã được giáo viên duyệt
            normalized_student = re.sub(r"\s+", "", student_str).lower()
            normalized_accepted = [re.sub(r"\s+", "", a).lower() for a in accepted_list]
            if normalized_student in normalized_accepted:
                earned_total += max_points
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "SHORT_ANSWER",
                    "status": "DA_CHAM",
                    "student_answer": student_str,
                    "correct_answer": primary_key,
                    "score": round(max_points, 4),
                    "max_points": max_points,
                    "is_correct": True,
                    "note": "Đúng đáp số chuẩn",
                }
                continue

            # 2) Khớp số thập phân chuẩn hóa (ví dụ 0,5 và 0.50 khi allow_comma_decimal=True)
            stu_dec = _normalize_decimal_token(student_str, allow_comma_decimal=allow_comma_decimal)
            acc_decimals = [
                d
                for d in (
                    _normalize_decimal_token(a, allow_comma_decimal=allow_comma_decimal)
                    for a in accepted_list
                )
                if d is not None
            ]

            if stu_dec is not None and acc_decimals:
                if any(stu_dec == ad for ad in acc_decimals):
                    earned_total += max_points
                    q_results[qid] = {
                        "question_id": qid,
                        "label": label,
                        "type": "SHORT_ANSWER",
                        "status": "DA_CHAM",
                        "student_answer": student_str,
                        "correct_answer": primary_key,
                        "score": round(max_points, 4),
                        "max_points": max_points,
                        "is_correct": True,
                        "note": "Đúng giá trị số",
                    }
                else:
                    # Học sinh nhập một con số thuần túy khác hẳn giá trị đáp án (ví dụ nhập 3 khi đáp án là 0.5)
                    q_results[qid] = {
                        "question_id": qid,
                        "label": label,
                        "type": "SHORT_ANSWER",
                        "status": "DA_CHAM",
                        "student_answer": student_str,
                        "correct_answer": primary_key,
                        "score": 0.0,
                        "max_points": max_points,
                        "is_correct": False,
                        "note": f"Sai giá trị số (Đáp án: {primary_key})",
                    }
                continue

            # 3) Nếu học sinh nhập phân số, căn thức, đơn vị hoặc dạng tương đương chưa có trong accepted_answers -> ĐƯA VÀO CẦN XEM LẠI, KHÔNG TỰ TRỪ ĐIỂM!
            if EQUIVALENT_OR_EXPRESSION_RE.search(student_str) or stu_dec is None:
                has_ungraded_or_review = True
                review_items.append(
                    {
                        "question_id": qid,
                        "reason_code": "UNAPPROVED_EQUIVALENT_FORM",
                        "detail": (
                            f"{label}: Học sinh nhập '{student_str}' (đáp án chuẩn '{primary_key}') — "
                            "dạng biểu thức/tương đương chưa có quy tắc quy đổi tự động, chuyển Cần xem lại, không tự cho 0."
                        ),
                    }
                )
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "SHORT_ANSWER",
                    "status": "CAN_XEM_LAI",
                    "student_answer": student_str,
                    "correct_answer": primary_key,
                    "score": None,
                    "max_points": max_points,
                    "is_correct": None,
                    "note": "Dạng tương đương chưa có quy tắc — Cần giáo viên xem lại (không tự trừ điểm)",
                }
            else:
                q_results[qid] = {
                    "question_id": qid,
                    "label": label,
                    "type": "SHORT_ANSWER",
                    "status": "DA_CHAM",
                    "student_answer": student_str,
                    "correct_answer": primary_key,
                    "score": 0.0,
                    "max_points": max_points,
                    "is_correct": False,
                    "note": f"Sai đáp số (Đáp án: {primary_key})",
                }

        else:
            # ESSAY / TỰ LUẬN: không tự cho 0 bằng code, để chờ chấm tay trên ảnh
            has_ungraded_or_review = True
            q_results[qid] = {
                "question_id": qid,
                "label": label,
                "type": "ESSAY",
                "status": "CHO_CHAM_TU_LUAN",
                "score": None,
                "max_points": max_points,
                "note": "Câu tự luận chấm trên ảnh bài làm",
            }

    return {
        "question_scores": q_results,
        "review_items": review_items,
        "needs_review": len(review_items) > 0,
        "complete": not has_ungraded_or_review,
        "computed_score": None if has_ungraded_or_review else round(earned_total, 2),
        "partial_earned_score": round(earned_total, 2),
    }
