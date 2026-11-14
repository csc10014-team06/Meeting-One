from ai.speech import eval_gt, transcript

GT = '''SEG_001\tlong_th\t"
- Ê, mọi người có mặt đủ chưa? Rồi, mình bắt đầu nha.
"\t
PART 2 - X\t\t\t
SEG_002\tvy_th\t"
- Ừ, t thấy nên cho người khác thử thật =))))
"\t
SEG_003\tnhat_dm\t"- Phần xử lý âm thanh bên t cũng còn một lỗi."\t
'''


def _pred(names, texts):
    segs = [{"segment_id": f"seg_{i:04d}", "speaker_id": sid, "start_ms": i * 1000, "end_ms": i * 1000 + 900, "text": t}
            for i, (sid, t) in enumerate(texts, 1)]
    doc = {"format_version": "1.0.0", "meeting_id": "x", "meeting_date": "2026-11-14",
           "audio": {"file_name": None, "duration_ms": 9000, "language": "vi-VN"},
           "speakers": [{"speaker_id": k, "display_name": v} for k, v in names.items()], "segments": segs}
    transcript.validate(doc)
    return doc


def test_parse_gt_maps_usernames_and_skips_parts():
    t = eval_gt.parse_gt(GT)
    assert [x["speaker"] for x in t] == ["Long", "Vy", "M.Nhật"]
    assert "PART" not in t[1]["text"] and eval_gt.words(t[1]["text"])[-1] == "thật"


def test_evaluate_perfect_and_swapped():
    gt = eval_gt.parse_gt(GT)
    texts = [("spk_01", "Ê mọi người có mặt đủ chưa rồi mình bắt đầu nha"),
             ("spk_02", "ừ t thấy nên cho người khác thử thật"),
             ("spk_03", "phần xử lý âm thanh bên t cũng còn một lỗi")]
    ok = eval_gt.evaluate(_pred({"spk_01": "Long", "spk_02": "Vy", "spk_03": "M.Nhật"}, texts), gt)
    assert ok["wer"] == 0 and ok["speaker_acc_by_name"] == 1 and ok["turn_acc"] == 1
    # diarization right but two names swapped, one unknown
    bad = eval_gt.evaluate(_pred({"spk_01": "Vy", "spk_02": "Long", "spk_03": None}, texts), gt)
    assert bad["speaker_acc_by_name"] == 0 and bad["speaker_acc_best_mapping"] == 1 and bad["turn_acc"] == 0
    assert "Long" in eval_gt.to_markdown(bad)
