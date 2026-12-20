import React, { useEffect, useState } from 'react';
import {
  CheckCircle,
  FileUp,
  KeyRound,
  Save,
  Send,
  UserCheck,
  ZoomIn,
  ZoomOut,
  FileText,
  Trash2,
} from 'lucide-react';
import { apiFetch, formatVnDateTime, GRADING_STATUS_LABELS } from '../api';

interface AnnotationItem {
  id: string;
  page_no: number;
  kind: 'mcq_choice' | 'tf_choice' | 'essay_step';
  x: number;
  y: number;
  w: number;
  h: number;
  is_correct: boolean;
  student_selected: boolean;
  crossed_out: boolean;
  comment: string;
  points: number | null;
}

interface TeacherGradingWorkspaceProps {
  submissionCode: string;
  rosterStudents: any[];
  onClose: () => void;
  onUpdated: () => void;
}

export const TeacherGradingWorkspace: React.FC<TeacherGradingWorkspaceProps> = ({
  submissionCode,
  rosterStudents,
  onClose,
  onUpdated,
}) => {
  const [detail, setDetail] = useState<any | null>(null);
  const [versions, setVersions] = useState<any[]>([]);
  const [selectedVerNo, setSelectedVerNo] = useState<number>(1);
  const [activePageNo, setActivePageNo] = useState<number>(1);
  const [zoomPct, setZoomPct] = useState<number>(100);

  // Công cụ đóng dấu lên ảnh
  const [toolKind, setToolKind] = useState<'mcq_choice' | 'tf_choice' | 'essay_step'>('mcq_choice');
  const [toolCorrect, setToolCorrect] = useState<boolean>(true);
  const [toolStepComment, setToolStepComment] = useState<string>('');
  const [toolStepPoints, setToolStepPoints] = useState<string>('');

  // Dữ liệu chấm
  const [questionScores, setQuestionScores] = useState<Record<string, any>>({});
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);
  const [totalScoreInput, setTotalScoreInput] = useState<string>('');
  const [hasMissingPages, setHasMissingPages] = useState<boolean>(false);
  const [incompleteReason, setIncompleteReason] = useState<string>('');
  const [reviewFlag, setReviewFlag] = useState<boolean>(false);
  const [reviewReason, setReviewReason] = useState<string>('');
  const [teacherComment, setTeacherComment] = useState<string>('');
  const [editNote, setEditNote] = useState<string>('');

  // Xác minh danh tính & cấp mã xem riêng
  const [linkStudentId, setLinkStudentId] = useState<string>('');
  const [issuedToken, setIssuedToken] = useState<string>('');
  const [msg, setMsg] = useState<{ type: 'info' | 'success' | 'danger' | 'warning'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadSubmission() {
    try {
      const res = await apiFetch(`/api/teacher/submissions/${encodeURIComponent(submissionCode)}`);
      setDetail(res.submission);
      setVersions(res.versions || []);
      const activeV =
        (res.versions || []).find((v: any) => v.is_selected_for_grading === 1) || res.versions?.[0];
      if (activeV) {
        hydrateVersionState(activeV, res.submission);
      }
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    }
  }

  function hydrateVersionState(v: any, sub: any) {
    setSelectedVerNo(v.version_no);
    setActivePageNo(1);
    const gr = v.grade_record;
    const rubricQuestions: any[] = sub?.rubric?.questions || [];
    const existingQS = gr?.question_scores || {};

    const mergedQS: Record<string, any> = { ...existingQS };
    for (const rq of rubricQuestions) {
      const qid = String(rq.id);
      if (!mergedQS[qid]) {
        mergedQS[qid] = {
          question_id: qid,
          label: rq.label || qid,
          type: rq.type || 'ESSAY',
          status: 'DA_CHAM',
          score: null,
          max_points: rq.max_points ?? 1.0,
          note: '',
        };
      }
    }
    setQuestionScores(mergedQS);
    setAnnotations(gr?.annotations || []);
    setTotalScoreInput(gr?.total_score !== null && gr?.total_score !== undefined ? String(gr.total_score) : '');
    setHasMissingPages(Boolean(gr?.has_missing_or_unreadable_pages));
    setIncompleteReason(gr?.incomplete_reason || '');
    setReviewFlag(Boolean(gr?.review_flag));
    setReviewReason(gr?.review_reason || '');
    setTeacherComment(gr?.teacher_comment || '');
    setLinkStudentId(sub?.student_id ? String(sub.student_id) : '');
  }

  useEffect(() => {
    loadSubmission();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [submissionCode]);

  const currentVersion = versions.find((v) => v.version_no === selectedVerNo);
  const isSelectedVersion = Boolean(currentVersion && currentVersion.is_selected_for_grading === 1);

  function recomputeSumFromQuestions(nextQS: Record<string, any>) {
    const entries = Object.values(nextQS);
    if (entries.length === 0) return;
    let sum = 0;
    let anyMissingOrReview = false;
    for (const item of entries) {
      if (item.status === 'THIEU_TRANG_HOAC_MO' || item.status === 'CAN_XEM_LAI') {
        anyMissingOrReview = true;
      } else if (item.status === 'BO_TRONG_RO_RANG') {
        sum += 0;
      } else if (item.score !== null && item.score !== '' && !Number.isNaN(Number(item.score))) {
        sum += Number(item.score);
      } else {
        anyMissingOrReview = true;
      }
    }
    if (anyMissingOrReview) {
      setTotalScoreInput('');
    } else {
      setTotalScoreInput(String(Math.round(sum * 100) / 100));
    }
  }

  function handleCanvasClick(e: React.MouseEvent<HTMLDivElement>) {
    if (!isSelectedVersion) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = Math.max(0.02, Math.min(0.98, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0.02, Math.min(0.98, (e.clientY - rect.top) / rect.height));
    const newAnn: AnnotationItem = {
      id: crypto.randomUUID(),
      page_no: activePageNo,
      kind: toolKind,
      x: Math.round(nx * 1000) / 1000,
      y: Math.round(ny * 1000) / 1000,
      w: 0.048,
      h: 0.038,
      is_correct: toolCorrect,
      student_selected: true,
      crossed_out: false,
      comment: toolKind === 'essay_step' ? toolStepComment : '',
      points:
        toolKind === 'essay_step' && toolStepPoints.trim() !== ''
          ? Number(toolStepPoints)
          : null,
    };
    setAnnotations((prev) => [...prev, newAnn]);
    if (toolKind === 'essay_step') {
      setToolStepComment('');
      setToolStepPoints('');
    }
  }

  async function handleSaveDraft(markReconciled: boolean) {
    if (!currentVersion) return;
    setBusy(true);
    setMsg(null);
    try {
      const parsedTotal =
        totalScoreInput.trim() === '' ? null : Number(totalScoreInput.replace(',', '.'));
      const res = await apiFetch(
        `/api/teacher/submissions/${encodeURIComponent(submissionCode)}/versions/${selectedVerNo}/grade`,
        {
          method: 'POST',
          body: JSON.stringify({
            question_scores: questionScores,
            annotations,
            total_score: parsedTotal,
            has_missing_or_unreadable_pages: hasMissingPages,
            incomplete_reason: incompleteReason,
            review_flag: reviewFlag,
            review_reason: reviewReason,
            teacher_comment: teacherComment,
            generate_annotated_pdf: true,
            mark_reconciled: markReconciled,
            edit_note: editNote,
          }),
        }
      );
      setMsg({
        type: 'success',
        text: res.requires_republish
          ? 'Đã lưu bản chỉnh sửa & tạo PDF mới (có mở lề trắng). Bài đang chờ thầy bấm Công bố lại bản chỉnh sửa.'
          : `Đã lưu bản chấm (${GRADING_STATUS_LABELS[res.grading_status]?.text || res.grading_status}) & xuất PDF đã chấm vào 03_Bai_da_cham.`,
      });
      await loadSubmission();
      onUpdated();
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handlePublishNow() {
    setBusy(true);
    setMsg(null);
    try {
      await apiFetch(`/api/teacher/submissions/${encodeURIComponent(submissionCode)}/publish`, {
        method: 'POST',
      });
      setMsg({ type: 'success', text: 'Đã CÔNG BỐ chính thức điểm và PDF đã chấm cho học sinh!' });
      await loadSubmission();
      onUpdated();
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleVerifyIdentity() {
    setBusy(true);
    setMsg(null);
    try {
      await apiFetch(`/api/teacher/submissions/${encodeURIComponent(submissionCode)}/verify-identity`, {
        method: 'POST',
        body: JSON.stringify({
          student_id: linkStudentId ? Number(linkStudentId) : null,
          confirm_unlisted_verified: !linkStudentId,
        }),
      });
      setMsg({ type: 'success', text: 'Đã xác minh danh tính người nộp bài.' });
      await loadSubmission();
      onUpdated();
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleIssuePrivateToken() {
    setBusy(true);
    setMsg(null);
    try {
      const res = await apiFetch(
        `/api/teacher/submissions/${encodeURIComponent(submissionCode)}/issue-private-view-token`,
        { method: 'POST' }
      );
      setIssuedToken(res.private_view_token);
      await loadSubmission();
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleAttachExternalPdf(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    setBusy(true);
    setMsg(null);
    const fd = new FormData();
    fd.append('file', f);
    try {
      await apiFetch(
        `/api/teacher/submissions/${encodeURIComponent(submissionCode)}/versions/${selectedVerNo}/attach-graded-pdf`,
        { method: 'POST', body: fd }
      );
      setMsg({ type: 'success', text: 'Đã đính kèm tệp PDF đã chấm ngoài lên 03_Bai_da_cham.' });
      await loadSubmission();
    } catch (err: any) {
      setMsg({ type: 'danger', text: err.message });
    } finally {
      setBusy(false);
      e.target.value = '';
    }
  }

  if (!detail) {
    return <div className="card">Đang tải hồ sơ bài nộp {submissionCode}...</div>;
  }

  const pageAnns = annotations.filter((a) => a.page_no === activePageNo);

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
        <div>
          <h2 style={{ marginBottom: '0.2rem' }}>
            Chấm bài: {detail.claimed_full_name} ({detail.claimed_class_name}) — <code>{detail.submission_code}</code>
          </h2>
          <div className="hint">
            Đề: <strong>{detail.display_title}</strong> ({detail.batch_code}) • Phiên bản hướng dẫn chấm: v{detail.rubric_version}
          </div>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onClose}>
          ← Quay lại bảng danh sách bài
        </button>
      </div>

      {msg ? (
        <div className={`alert alert-${msg.type}`} role="status">
          {msg.text}
        </div>
      ) : null}

      {/* Thanh chọn phiên bản nộp (Lần 1, Lần 2...) tách biệt rõ ràng */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center', marginBottom: '1rem', padding: '0.65rem', background: 'var(--bg-subtle)', borderRadius: '10px' }}>
        <strong>Lịch sử các lần nộp:</strong>
        {versions.map((v) => (
          <button
            key={v.version_no}
            type="button"
            className={`btn ${v.version_no === selectedVerNo ? 'btn-active' : 'btn-secondary'}`}
            onClick={() => hydrateVersionState(v, detail)}
          >
            Lần {v.version_no} ({formatVnDateTime(v.submitted_at)})
            {v.is_selected_for_grading === 1 ? ' ★ Bản đang chọn chấm' : ' [Bản cũ lưu trữ]'}
          </button>
        ))}
      </div>

      {!isSelectedVersion ? (
        <div className="alert alert-warning">
          Thầy đang xem lại ảnh lưu trữ của <strong>Lần {selectedVerNo} (Bản cũ)</strong>. Học sinh đã nộp Lần {detail.active_version_no} mới hơn — hệ thống khóa ghi điểm trên bản cũ để không bao giờ trộn ảnh hay đè điểm sang lần mới.
        </div>
      ) : null}

      <div className="grading-split">
        {/* CỘT TRÁI: XEM ẢNH TỪNG TRANG, PHÓNG TO & ĐÓNG DẤU TRÊN ẢNH */}
        <div style={{ border: '1px solid var(--border)', borderRadius: '12px', padding: '0.85rem' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', marginBottom: '0.75rem' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
              {(currentVersion?.pages || []).map((p: any) => (
                <button
                  key={p.page_no}
                  type="button"
                  className={`btn ${p.page_no === activePageNo ? 'btn-active' : 'btn-ghost'}`}
                  onClick={() => setActivePageNo(p.page_no)}
                >
                  Trang {p.page_no} {p.is_blurry ? '⚠️' : ''}
                </button>
              ))}
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
              <button type="button" className="btn btn-ghost" onClick={() => setZoomPct((z) => Math.max(50, z - 25))} aria-label="Thu nhỏ">
                <ZoomOut size={18} aria-hidden="true" />
              </button>
              <strong>{zoomPct}%</strong>
              <button type="button" className="btn btn-ghost" onClick={() => setZoomPct((z) => Math.min(225, z + 25))} aria-label="Phóng to">
                <ZoomIn size={18} aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Thanh công cụ đóng dấu chuẩn đặc tả: khoanh viền rỗng xanh/đỏ cho TN/Đ-S, dấu đỏ + lề trắng mở rộng cho Tự luận */}
          {isSelectedVersion ? (
            <div style={{ background: 'var(--bg-subtle)', padding: '0.65rem', borderRadius: '8px', marginBottom: '0.75rem', fontSize: '0.9rem' }}>
              <div style={{ fontWeight: 700, marginBottom: '0.35rem' }}>
                Click lên ảnh để đặt dấu chấm (Ảnh gốc giữ nguyên; bản PDF chấm mở thêm lề trắng bên phải để ghi giải thích, không che chữ học sinh):
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center' }}>
                <select
                  aria-label="Loại dấu chấm trên ảnh"
                  value={toolKind}
                  onChange={(e) => setToolKind(e.target.value as any)}
                  style={{ padding: '0.35rem 0.5rem' }}
                >
                  <option value="mcq_choice">Khoanh viền rỗng lựa chọn TN (A/B/C/D)</option>
                  <option value="tf_choice">Khoanh viền rỗng ô Đúng/Sai</option>
                  <option value="essay_step">Dấu đỏ cạnh bước Tự luận + ghi chú ra lề trắng</option>
                </select>
                <button
                  type="button"
                  className={`btn ${toolCorrect ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setToolCorrect(true)}
                >
                  ✓ Đúng (Viền xanh)
                </button>
                <button
                  type="button"
                  className={`btn ${!toolCorrect ? 'btn-danger' : 'btn-secondary'}`}
                  onClick={() => setToolCorrect(false)}
                >
                  ✗ Sai / Sửa bước (Đỏ)
                </button>
              </div>
              {toolKind === 'essay_step' ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginTop: '0.45rem' }}>
                  <input
                    type="text"
                    aria-label="Giải thích bước tự luận ghi ra lề trắng"
                    placeholder="Lời giải thích bước này (sẽ in ở lề trắng bên phải PDF)"
                    value={toolStepComment}
                    onChange={(e) => setToolStepComment(e.target.value)}
                    style={{ flex: 1, padding: '0.4rem 0.6rem', border: '1px solid var(--border-strong)' }}
                  />
                  <input
                    type="text"
                    aria-label="Điểm thành phần bước này"
                    placeholder="Điểm bước (vd 0.5)"
                    value={toolStepPoints}
                    onChange={(e) => setToolStepPoints(e.target.value)}
                    style={{ width: '145px', padding: '0.4rem 0.6rem', border: '1px solid var(--border-strong)' }}
                  />
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="canvas-viewport">
            {currentVersion?.pages?.length ? (
              <div
                className="annotatable-stage"
                style={{ width: `${zoomPct}%` }}
                onClick={handleCanvasClick}
              >
                <img
                  src={`/api/teacher/submissions/${encodeURIComponent(submissionCode)}/versions/${selectedVerNo}/pages/${activePageNo}/image`}
                  alt={`Bài làm trang ${activePageNo}`}
                  style={{ width: '100%', height: 'auto' }}
                />
                {pageAnns.map((ann, idx) => (
                  <div
                    key={ann.id}
                    className={`ann-marker ${ann.kind !== 'essay_step' ? 'ann-hollow-circle' : ''}`}
                    style={{
                      left: `${ann.x * 100}%`,
                      top: `${ann.y * 100}%`,
                      width: ann.kind !== 'essay_step' ? `${ann.w * 100}%` : 'auto',
                      height: ann.kind !== 'essay_step' ? `${ann.h * 100}%` : 'auto',
                      borderColor: ann.is_correct ? '#15803d' : '#dc2626',
                      color: '#dc2626',
                      fontWeight: 800,
                      background: ann.kind === 'essay_step' ? 'rgba(255,255,255,0.85)' : 'transparent',
                      padding: ann.kind === 'essay_step' ? '1px 4px' : 0,
                      borderRadius: ann.kind === 'essay_step' ? '4px' : '999px',
                    }}
                    title={ann.comment || (ann.is_correct ? 'Đúng' : 'Sai')}
                    onClick={(ev) => ev.stopPropagation()}
                  >
                    {ann.kind === 'essay_step' ? `${ann.is_correct ? '✓' : '✗'}[${idx + 1}]` : null}
                  </div>
                ))}
              </div>
            ) : (
              <div style={{ color: '#fff', padding: '1rem' }}>Không có ảnh trang nào.</div>
            )}
          </div>

          {pageAnns.length > 0 && isSelectedVersion ? (
            <div style={{ marginTop: '0.6rem', display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
              {pageAnns.map((ann, idx) => (
                <span key={ann.id} className="pill pill-slate" style={{ gap: '0.35rem' }}>
                  {ann.kind === 'essay_step'
                    ? `Bước [${idx + 1}]: ${ann.comment || '(dấu đỏ)'}`
                    : `${ann.kind === 'mcq_choice' ? 'TN' : 'Đ/S'} (${ann.is_correct ? 'Viền xanh' : 'Viền đỏ'})`}
                  <button
                    type="button"
                    aria-label="Xóa dấu chấm này"
                    onClick={() => setAnnotations((prev) => prev.filter((x) => x.id !== ann.id))}
                    style={{ border: 0, background: 'none', cursor: 'pointer', minBlockSize: '24px', color: 'var(--danger)' }}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </button>
                </span>
              ))}
            </div>
          ) : null}
        </div>

        {/* CỘT PHẢI: XÁC MINH DANH TÍNH, CHẤM TỪNG CÂU, XUẤT PDF & CÔNG BỐ CÓ KIỂM SOÁT */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
          {/* 1. Xác minh danh tính & Mã xem riêng */}
          <div style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
              <strong>1. Danh tính người nộp</strong>
              <span className={`pill ${detail.identity_status === 'DA_XAC_MINH' ? 'pill-green' : 'pill-amber'}`}>
                {detail.identity_status === 'DA_XAC_MINH' ? 'Đã xác minh' : 'Chờ xác minh danh tính'}
              </span>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
              <select
                aria-label="Gắn với học sinh trong danh sách lớp"
                value={linkStudentId}
                onChange={(e) => setLinkStudentId(e.target.value)}
                style={{ flex: 1, padding: '0.45rem' }}
              >
                <option value="">-- Xác nhận độc lập (ngoài danh sách sẵn) --</option>
                {rosterStudents.map((st) => (
                  <option key={st.id} value={st.id}>
                    {st.student_code} — {st.full_name} (Lớp {st.class_name})
                  </option>
                ))}
              </select>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={handleVerifyIdentity}>
                <UserCheck size={16} aria-hidden="true" /> Xác minh
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || detail.identity_status !== 'DA_XAC_MINH'}
                onClick={handleIssuePrivateToken}
              >
                <KeyRound size={16} aria-hidden="true" /> Cấp mã xem riêng
              </button>
            </div>
            {issuedToken ? (
              <div className="alert alert-success" style={{ marginTop: '0.5rem', marginBottom: 0 }}>
                Mã xem bài riêng mới cấp (chỉ hiện 1 lần, gửi riêng cho học sinh):{' '}
                <strong style={{ fontSize: '1.1rem' }}>{issuedToken}</strong>
              </div>
            ) : detail.private_access_token_hint ? (
              <div className="hint" style={{ marginTop: '0.35rem' }}>
                Đã cấp mã xem riêng: <code>{detail.private_access_token_hint}</code>
              </div>
            ) : null}
          </div>

          {/* 2. Nhập điểm từng câu/ý (phân biệt Bỏ trống rõ ràng vs Thiếu/Mờ trang) */}
          <div style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
              <strong>2. Điểm từng câu / ý</strong>
              <span className={`pill ${GRADING_STATUS_LABELS[currentVersion?.grading_status]?.pill || 'pill-slate'}`}>
                {GRADING_STATUS_LABELS[currentVersion?.grading_status]?.text || currentVersion?.grading_status}
              </span>
            </div>

            {Object.keys(questionScores).length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem', marginBottom: '0.85rem' }}>
                {Object.entries(questionScores).map(([qid, qv]: [string, any]) => (
                  <div key={qid} style={{ padding: '0.55rem', background: 'var(--bg-subtle)', borderRadius: '8px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                      <strong>
                        {qv.label || qid} (Tối đa {qv.max_points}đ)
                      </strong>
                      <select
                        aria-label={`Trạng thái câu ${qv.label || qid}`}
                        value={qv.status || 'DA_CHAM'}
                        disabled={!isSelectedVersion}
                        onChange={(e) => {
                          const st = e.target.value;
                          const next = {
                            ...questionScores,
                            [qid]: {
                              ...qv,
                              status: st,
                              score:
                                st === 'BO_TRONG_RO_RANG'
                                  ? 0
                                  : st === 'THIEU_TRANG_HOAC_MO' || st === 'CAN_XEM_LAI'
                                  ? null
                                  : qv.score,
                            },
                          };
                          setQuestionScores(next);
                          if (st === 'THIEU_TRANG_HOAC_MO') setHasMissingPages(true);
                          recomputeSumFromQuestions(next);
                        }}
                        style={{ padding: '0.3rem 0.5rem', minBlockSize: '38px' }}
                      >
                        <option value="DA_CHAM">Đã chấm điểm</option>
                        <option value="BO_TRONG_RO_RANG">Bỏ trống rõ ràng (0 điểm)</option>
                        <option value="THIEU_TRANG_HOAC_MO">Trang thiếu / ảnh mờ (Không tự cho 0)</option>
                        <option value="CAN_XEM_LAI">Cần xem lại</option>
                      </select>
                      <input
                        type="text"
                        aria-label={`Điểm câu ${qv.label || qid}`}
                        disabled={!isSelectedVersion || qv.status === 'THIEU_TRANG_HOAC_MO' || qv.status === 'CAN_XEM_LAI'}
                        placeholder="Điểm"
                        value={qv.score !== null && qv.score !== undefined ? String(qv.score) : ''}
                        onChange={(e) => {
                          const val = e.target.value;
                          const num = val.trim() === '' ? null : Number(val.replace(',', '.'));
                          const next = {
                            ...questionScores,
                            [qid]: { ...qv, score: Number.isNaN(num as number) ? val : num },
                          };
                          setQuestionScores(next);
                          recomputeSumFromQuestions(next);
                        }}
                        style={{ width: '90px', padding: '0.35rem 0.5rem', minBlockSize: '38px', border: '1px solid var(--border-strong)' }}
                      />
                    </div>
                    {qv.note ? <div className="hint">{qv.note}</div> : null}
                  </div>
                ))}
              </div>
            ) : null}

            <div className="field">
              <label>Tổng điểm (để trống nếu thiếu ảnh / chưa chốt — không tự biến thành 0)</label>
              <input
                type="text"
                disabled={!isSelectedVersion}
                value={totalScoreInput}
                onChange={(e) => setTotalScoreInput(e.target.value)}
              />
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                disabled={!isSelectedVersion}
                checked={hasMissingPages}
                onChange={(e) => {
                  setHasMissingPages(e.target.checked);
                  if (e.target.checked && totalScoreInput === '0') setTotalScoreInput('');
                }}
              />
              <span>Bài bị thiếu trang hoặc ảnh mờ không đọc được (giữ trống điểm để yêu cầu bổ sung, không tự cho 0)</span>
            </label>
            {hasMissingPages ? (
              <div className="field">
                <label>Ghi chú trang thiếu / không đọc được</label>
                <input
                  type="text"
                  value={incompleteReason}
                  onChange={(e) => setIncompleteReason(e.target.value)}
                />
              </div>
            ) : null}

            <label className="checkbox-row">
              <input
                type="checkbox"
                disabled={!isSelectedVersion}
                checked={reviewFlag}
                onChange={(e) => setReviewFlag(e.target.checked)}
              />
              <span>Đưa vào danh sách Cần xem lại (chưa cho phép công bố)</span>
            </label>
            {reviewFlag ? (
              <div className="field">
                <label>Lý do Cần xem lại</label>
                <input type="text" value={reviewReason} onChange={(e) => setReviewReason(e.target.value)} />
              </div>
            ) : null}

            <div className="field">
              <label>Nhận xét chi tiết của Giáo viên</label>
              <textarea
                rows={3}
                disabled={!isSelectedVersion}
                value={teacherComment}
                onChange={(e) => setTeacherComment(e.target.value)}
              />
            </div>

            {currentVersion?.grading_status === 'DA_CONG_BO' ||
            currentVersion?.grading_status === 'CO_BAN_SUA_CHO_CONG_BO_LAI' ? (
              <div className="field">
                <label>Lý do chỉnh sửa bài đã công bố (lưu vào lịch sử công bố)</label>
                <input type="text" value={editNote} onChange={(e) => setEditNote(e.target.value)} />
              </div>
            ) : null}

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || !isSelectedVersion}
                onClick={() => handleSaveDraft(false)}
              >
                <Save size={18} aria-hidden="true" /> Lưu chấm nháp &amp; Xuất PDF
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || !isSelectedVersion}
                onClick={() => handleSaveDraft(true)}
              >
                <CheckCircle size={18} aria-hidden="true" /> Lưu &amp; Đánh dấu Đã đối soát
              </button>
              <label className="btn btn-ghost" style={{ cursor: 'pointer' }}>
                <FileUp size={18} aria-hidden="true" /> Đính kèm PDF chấm ngoài
                <input type="file" accept="application/pdf" hidden onChange={handleAttachExternalPdf} />
              </label>
            </div>

            {currentVersion?.grade_record?.graded_pdf_local_path ? (
              <div style={{ marginTop: '0.75rem', display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                <a
                  className="btn btn-secondary"
                  href={`/api/teacher/submissions/${encodeURIComponent(submissionCode)}/versions/${selectedVerNo}/graded-pdf`}
                  target="_blank"
                  rel="noreferrer"
                >
                  <FileText size={18} aria-hidden="true" /> Xem trước PDF đã chấm (Lần {selectedVerNo})
                </a>
                {isSelectedVersion ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={handlePublishNow}
                  >
                    <Send size={18} aria-hidden="true" />{' '}
                    {currentVersion.grading_status === 'CO_BAN_SUA_CHO_CONG_BO_LAI'
                      ? 'Công bố lại bản chỉnh sửa'
                      : 'Công bố bài này cho học sinh'}
                  </button>
                ) : null}
              </div>
            ) : null}

            {/* Lịch sử công bố & chỉnh sửa */}
            {currentVersion?.publication_history?.length > 0 ? (
              <div style={{ marginTop: '0.85rem', borderTop: '1px solid var(--border)', paddingTop: '0.6rem' }}>
                <strong>Lịch sử công bố &amp; chỉnh sửa:</strong>
                <ul className="hint" style={{ paddingLeft: '1.1rem', margin: '0.35rem 0 0' }}>
                  {currentVersion.publication_history.map((h: any) => (
                    <li key={h.id}>
                      {formatVnDateTime(h.created_at)} — <strong>{h.action}</strong> ({h.old_score ?? '—'} → {h.new_score ?? '—'}đ): {h.note} ({h.actor_name})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
};
