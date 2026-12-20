import React, { useEffect, useId, useRef, useState } from 'react';
import {
  Camera,
  CheckCircle2,
  FileText,
  ImagePlus,
  LogIn,
  LogOut,
  RefreshCw,
  RotateCw,
  ShieldCheck,
  Trash2,
  ArrowUp,
  ArrowDown,
  AlertTriangle,
  Eye,
} from 'lucide-react';
import { apiFetch, formatVnDateTime, type HealthInfo } from '../api';

interface LocalPageSlot {
  uid: string;
  file: File;
  previewUrl: string;
  rotationDeg: number;
  uploadStatus: 'idle' | 'uploading' | 'saved' | 'error';
  errorMsg: string;
  warnings: string[];
  serverDriveId: string;
}

interface StudentPortalProps {
  student: HealthInfo['student'];
  initialBatchCode: string;
  onAuthChanged: () => void;
}

export const StudentPortal: React.FC<StudentPortalProps> = ({
  student,
  initialBatchCode,
  onAuthChanged,
}) => {
  const formUid = useId();
  const [subTab, setSubTab] = useState<'submit' | 'my_work'>('submit');

  // Đăng nhập học sinh
  const [loginCode, setLoginCode] = useState('');
  const [pin, setPin] = useState('');
  const [authMsg, setAuthMsg] = useState('');

  // Chọn khối / đề đang mở hoặc link riêng
  const [selectedGrade, setSelectedGrade] = useState(student?.grade || '6');
  const [directCodeInput, setDirectCodeInput] = useState(initialBatchCode || '');
  const [openBatches, setOpenBatches] = useState<any[]>([]);
  const [activeBatch, setActiveBatch] = useState<any | null>(null);
  const [loadingBatch, setLoadingBatch] = useState(false);
  const [portalError, setPortalError] = useState('');

  // Thông tin nộp bài
  const [claimedName, setClaimedName] = useState('');
  const [claimedClass, setClaimedClass] = useState('');
  const [attemptToken, setAttemptToken] = useState(() => crypto.randomUUID());
  const [versionId, setVersionId] = useState<number | null>(null);
  const [versionNo, setVersionNo] = useState<number | null>(null);
  const [submissionCode, setSubmissionCode] = useState<string>('');
  const [pages, setPages] = useState<LocalPageSlot[]>([]);
  const [blankBackConfirmed, setBlankBackConfirmed] = useState(false);
  const [missingPageNote, setMissingPageNote] = useState('');
  const [directAnswers, setDirectAnswers] = useState<Record<string, any>>({});
  const [submittingAll, setSubmittingAll] = useState(false);
  const [receiptResult, setReceiptResult] = useState<any | null>(null);

  // Khu vực "Bài của em"
  const [mySubmissions, setMySubmissions] = useState<any[]>([]);
  const [lookupSubCode, setLookupSubCode] = useState('');
  const [lookupPrivateToken, setLookupPrivateToken] = useState('');
  const [viewedResult, setViewedResult] = useState<any | null>(null);
  const [lookupError, setLookupError] = useState('');

  const cameraInputRef = useRef<HTMLInputElement>(null);
  const galleryInputRef = useRef<HTMLInputElement>(null);
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [replaceIndex, setReplaceIndex] = useState<number | null>(null);

  useEffect(() => {
    if (student?.grade) {
      setSelectedGrade(student.grade);
    }
  }, [student]);

  useEffect(() => {
    if (initialBatchCode) {
      loadDirectBatch(initialBatchCode);
    } else {
      loadOpenBatches(student?.grade || selectedGrade);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialBatchCode, student]);

  async function loadOpenBatches(gradeVal: string) {
    setPortalError('');
    try {
      const res = await apiFetch(`/api/student/open-batches?grade=${encodeURIComponent(gradeVal)}`);
      setOpenBatches(res.batches || []);
    } catch (err: any) {
      setPortalError(err.message);
    }
  }

  async function loadDirectBatch(code: string) {
    if (!code.trim()) return;
    setLoadingBatch(true);
    setPortalError('');
    try {
      const res = await apiFetch(`/api/student/batches/${encodeURIComponent(code.trim())}`);
      selectBatchForAttempt(res.batch);
    } catch (err: any) {
      setPortalError(err.message);
    } finally {
      setLoadingBatch(false);
    }
  }

  function selectBatchForAttempt(b: any) {
    setActiveBatch(b);
    setAttemptToken(crypto.randomUUID());
    setVersionId(null);
    setVersionNo(null);
    setSubmissionCode('');
    setPages([]);
    setBlankBackConfirmed(false);
    setMissingPageNote('');
    setDirectAnswers({});
    setReceiptResult(null);
    setPortalError('');
  }

  async function handleStudentLogin(e: React.FormEvent) {
    e.preventDefault();
    setAuthMsg('');
    try {
      await apiFetch('/api/auth/student/login', {
        method: 'POST',
        body: JSON.stringify({ login_code: loginCode, pin }),
      });
      setLoginCode('');
      setPin('');
      onAuthChanged();
    } catch (err: any) {
      setAuthMsg(err.message);
    }
  }

  async function handleStudentLogout() {
    await apiFetch('/api/auth/student/logout', { method: 'POST' });
    setMySubmissions([]);
    setViewedResult(null);
    onAuthChanged();
  }

  function handleAddFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const added: LocalPageSlot[] = Array.from(fileList).map((f) => ({
      uid: crypto.randomUUID(),
      file: f,
      previewUrl: URL.createObjectURL(f),
      rotationDeg: 0,
      uploadStatus: 'idle',
      errorMsg: '',
      warnings: [],
      serverDriveId: '',
    }));
    setPages((prev) => [...prev, ...added]);
  }

  function handleReplaceSingleFile(fileList: FileList | null) {
    if (!fileList || fileList.length === 0 || replaceIndex === null) return;
    const f = fileList[0];
    setPages((prev) =>
      prev.map((p, idx) =>
        idx === replaceIndex
          ? {
              ...p,
              file: f,
              previewUrl: URL.createObjectURL(f),
              rotationDeg: 0,
              uploadStatus: 'idle',
              errorMsg: '',
              warnings: [],
              serverDriveId: '',
            }
          : p
      )
    );
    setReplaceIndex(null);
  }

  function rotateSlot(idx: number) {
    setPages((prev) =>
      prev.map((p, i) =>
        i === idx
          ? {
              ...p,
              rotationDeg: (p.rotationDeg + 90) % 360,
              uploadStatus: 'idle',
              serverDriveId: '',
            }
          : p
      )
    );
  }

  async function removeSlot(idx: number) {
    const pageNo = idx + 1;
    if (versionId && pages[idx].uploadStatus === 'saved') {
      try {
        await apiFetch(`/api/student/submissions/${versionId}/pages/${pageNo}`, {
          method: 'DELETE',
        });
      } catch {
        // tiếp tục cập nhật danh sách cục bộ và đồng bộ lại khi nộp
      }
    }
    setPages((prev) => prev.filter((_, i) => i !== idx));
  }

  function moveSlot(idx: number, dir: -1 | 1) {
    const target = idx + dir;
    if (target < 0 || target >= pages.length) return;
    setPages((prev) => {
      const next = [...prev];
      const tmp = next[idx];
      next[idx] = { ...next[target], uploadStatus: 'idle', serverDriveId: '' };
      next[target] = { ...tmp, uploadStatus: 'idle', serverDriveId: '' };
      return next;
    });
  }

  async function ensureInitializedSession(): Promise<number> {
    if (versionId) return versionId;
    if (!activeBatch) throw new Error('Chưa chọn đề cần nộp.');
    const initRes = await apiFetch('/api/student/submissions/init', {
      method: 'POST',
      body: JSON.stringify({
        batch_code: activeBatch.batch_code,
        client_attempt_token: attemptToken,
        claimed_full_name: claimedName,
        claimed_class_name: claimedClass,
      }),
    });
    setVersionId(initRes.submission_version_id);
    setVersionNo(initRes.version_no);
    setSubmissionCode(initRes.submission_code);
    return initRes.submission_version_id;
  }

  async function uploadSingleSlot(verId: number, idx: number, slot: LocalPageSlot): Promise<boolean> {
    const pageNo = idx + 1;
    setPages((prev) =>
      prev.map((p, i) => (i === idx ? { ...p, uploadStatus: 'uploading', errorMsg: '' } : p))
    );
    const fd = new FormData();
    fd.append('rotation_deg', String(slot.rotationDeg));
    fd.append('file', slot.file);
    try {
      const res = await apiFetch(`/api/student/submissions/${verId}/pages/${pageNo}`, {
        method: 'POST',
        body: fd,
      });
      setPages((prev) =>
        prev.map((p, i) =>
          i === idx
            ? {
                ...p,
                uploadStatus: 'saved',
                errorMsg: '',
                warnings: res.page.warnings || [],
                serverDriveId: res.page.drive_file_id,
              }
            : p
        )
      );
      return true;
    } catch (err: any) {
      setPages((prev) =>
        prev.map((p, i) =>
          i === idx ? { ...p, uploadStatus: 'error', errorMsg: err.message } : p
        )
      );
      return false;
    }
  }

  async function handleRetryOnePage(idx: number) {
    setPortalError('');
    try {
      const verId = await ensureInitializedSession();
      await uploadSingleSlot(verId, idx, pages[idx]);
    } catch (err: any) {
      setPortalError(err.message);
    }
  }

  async function handleSubmitEntireAssignment(e: React.FormEvent) {
    e.preventDefault();
    if (submittingAll || !activeBatch) return;
    if (pages.length === 0) {
      setPortalError('Em hãy chụp hoặc chọn ít nhất 1 ảnh bài làm trước khi bấm Nộp bài.');
      return;
    }
    setPortalError('');
    setSubmittingAll(true);
    try {
      const verId = await ensureInitializedSession();
      // Tải tuần tự từng trang chưa lưu hoặc bị lỗi để hiện rõ tiến độ từng trang & cho phép thử lại khi rớt mạng
      let allSaved = true;
      for (let i = 0; i < pages.length; i++) {
        const cur = pages[i];
        if (cur.uploadStatus !== 'saved' || !cur.serverDriveId) {
          const ok = await uploadSingleSlot(verId, i, cur);
          if (!ok) {
            allSaved = false;
            break;
          }
        }
      }
      if (!allSaved) {
        setPortalError(
          'Có trang ảnh chưa tải lên được do mạng hoặc Drive gián đoạn. Bài CHƯA hoàn tất nộp — em hãy bấm Thử lại!'
        );
        return;
      }

      const fin = await apiFetch(`/api/student/submissions/${verId}/finalize`, {
        method: 'POST',
        body: JSON.stringify({
          idempotency_key: attemptToken,
          blank_back_confirmed: blankBackConfirmed,
          missing_page_note: missingPageNote,
          direct_answers: directAnswers,
        }),
      });
      setReceiptResult(fin);
    } catch (err: any) {
      setPortalError(err.message);
    } finally {
      setSubmittingAll(false);
    }
  }

  function startNewResubmissionAttempt() {
    if (!activeBatch) return;
    setAttemptToken(crypto.randomUUID());
    setVersionId(null);
    setVersionNo(null);
    setPages([]);
    setBlankBackConfirmed(false);
    setMissingPageNote('');
    setReceiptResult(null);
    setPortalError('');
  }

  async function loadMySubmissionsList() {
    setLookupError('');
    if (!student) return;
    try {
      const res = await apiFetch('/api/student/my-submissions');
      setMySubmissions(res.submissions || []);
    } catch (err: any) {
      setLookupError(err.message);
    }
  }

  useEffect(() => {
    if (subTab === 'my_work' && student) {
      loadMySubmissionsList();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab, student]);

  async function handleViewSinglePublishedWork(subCode: string, tokenOverride?: string) {
    setLookupError('');
    setViewedResult(null);
    const tok = (tokenOverride ?? lookupPrivateToken).trim();
    try {
      const headers: Record<string, string> = {};
      if (tok) headers['X-Private-View-Token'] = tok;
      const res = await apiFetch(
        `/api/student/my-submissions/${encodeURIComponent(subCode.trim())}`,
        { headers }
      );
      setViewedResult({ ...res, usedToken: tok });
    } catch (err: any) {
      setLookupError(err.message);
    }
  }

  const effectiveCoveredPages = pages.length + (blankBackConfirmed ? 1 : 0);
  const isShortOnPages = activeBatch && effectiveCoveredPages < activeBatch.expected_pages;

  return (
    <div className="student-narrow">
      {/* Thanh chuyển đổi Nộp bài vs Bài của em */}
      <div className="card" style={{ display: 'flex', gap: '0.5rem', padding: '0.6rem' }}>
        <button
          type="button"
          className={`btn ${subTab === 'submit' ? 'btn-active' : 'btn-ghost'}`}
          style={{ flex: 1 }}
          onClick={() => setSubTab('submit')}
        >
          <Camera size={20} aria-hidden="true" /> Nộp bài bằng ảnh
        </button>
        <button
          type="button"
          className={`btn ${subTab === 'my_work' ? 'btn-active' : 'btn-ghost'}`}
          style={{ flex: 1 }}
          onClick={() => setSubTab('my_work')}
        >
          <ShieldCheck size={20} aria-hidden="true" /> Bài của em
        </button>
      </div>

      {/* Khung tài khoản học sinh */}
      <div className="card">
        {student ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
            <div>
              <div style={{ fontWeight: 700, fontSize: '1.05rem' }}>
                Xin chào, {student.full_name}
              </div>
              <div className="hint">
                Mã HS: <strong>{student.student_code}</strong> • Lớp: <strong>{student.class_name}</strong> (Khối {student.grade}) •{' '}
                <span className="pill pill-green">Đã xác minh tài khoản</span>
              </div>
            </div>
            <button type="button" className="btn btn-secondary" onClick={handleStudentLogout}>
              <LogOut size={18} aria-hidden="true" /> Đăng xuất HS
            </button>
          </div>
        ) : (
          <details>
            <summary style={{ fontWeight: 700, cursor: 'pointer', minBlockSize: '36px', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <LogIn size={18} aria-hidden="true" /> Đăng nhập tài khoản Học sinh (Khuyên dùng để tự động điền tên & xem điểm)
            </summary>
            <form onSubmit={handleStudentLogin} style={{ marginTop: '0.85rem' }} aria-label="Đăng nhập học sinh">
              {authMsg ? <div className="alert alert-danger" role="alert">{authMsg}</div> : null}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.75rem' }}>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor={`${formUid}-stu-code`}>Mã đăng nhập HS *</label>
                  <input
                    id={`${formUid}-stu-code`}
                    name="login_code"
                    type="text"
                    required
                    autoComplete="username"
                    autoCorrect="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={loginCode}
                    onChange={(e) => setLoginCode(e.target.value)}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label htmlFor={`${formUid}-stu-pin`}>Mã PIN / Mật khẩu *</label>
                  <input
                    id={`${formUid}-stu-pin`}
                    name="pin"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={pin}
                    onChange={(e) => setPin(e.target.value)}
                  />
                </div>
              </div>
              <button type="submit" className="btn btn-primary" style={{ marginTop: '0.75rem' }}>
                Đăng nhập Học sinh
              </button>
            </form>
          </details>
        )}
      </div>

      {subTab === 'submit' ? (
        <>
          {portalError ? (
            <div className="alert alert-danger" role="alert">
              {portalError}
            </div>
          ) : null}

          {/* Chọn đề qua link mã đợt hoặc theo Khối */}
          {!activeBatch ? (
            <div className="card">
              <h2>1. Chọn đề cần nộp</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadDirectBatch(directCodeInput);
                }}
                style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '1.25rem' }}
              >
                <label htmlFor={`${formUid}-direct-batch`} style={{ width: '100%', fontWeight: 600 }}>
                  Nhập mã đợt từ link thầy/cô gửi:
                </label>
                <input
                  id={`${formUid}-direct-batch`}
                  name="batch_code"
                  type="text"
                  style={{ flex: 1, padding: '0.65rem 0.8rem', border: '1.5px solid var(--border-strong)' }}
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  value={directCodeInput}
                  onChange={(e) => setDirectCodeInput(e.target.value)}
                />
                <button type="submit" className="btn btn-primary" disabled={loadingBatch}>
                  Mở đúng đợt
                </button>
              </form>

              <hr style={{ border: 0, borderTop: '1px solid var(--border)', margin: '1rem 0' }} />

              <div className="field">
                <label htmlFor={`${formUid}-grade-pick`}>Hoặc chọn Khối để xem đề đang mở trong quyền:</label>
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <select
                    id={`${formUid}-grade-pick`}
                    value={selectedGrade}
                    disabled={Boolean(student)}
                    onChange={(e) => {
                      setSelectedGrade(e.target.value);
                      loadOpenBatches(e.target.value);
                    }}
                  >
                    {['6', '7', '8', '9', '10', '11', '12'].map((g) => (
                      <option key={g} value={g}>
                        Khối {g}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => loadOpenBatches(student?.grade || selectedGrade)}
                  >
                    <RefreshCw size={18} aria-hidden="true" /> Tải danh sách
                  </button>
                </div>
              </div>

              {openBatches.length === 0 ? (
                <div className="alert alert-info">
                  Hiện chưa có đề mở công khai cho Khối {student?.grade || selectedGrade}. Nếu thầy/cô gửi link riêng hoặc yêu cầu đăng nhập tài khoản lớp, em hãy đăng nhập hoặc nhập mã đợt ở trên.
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                  {openBatches.map((b) => (
                    <div
                      key={b.batch_code}
                      style={{
                        border: '1.5px solid var(--border)',
                        borderRadius: '12px',
                        padding: '0.95rem',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '0.45rem',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'start', gap: '0.5rem' }}>
                        <strong style={{ fontSize: '1.08rem' }}>{b.display_title}</strong>
                        <span className="pill pill-blue">
                          {b.assignment_type === 'KT_ANH' ? 'Kiểm tra nộp ảnh' : 'BTVN'}
                        </span>
                      </div>
                      <div className="hint">
                        Khối {b.grade} • Lớp {b.class_name} • Dự kiến {b.expected_pages} trang
                      </div>
                      <div className="hint">
                        Hạn nộp (Giờ VN): <strong>{formatVnDateTime(b.due_at_iso)}</strong>
                      </div>
                      <button
                        type="button"
                        className="btn btn-primary btn-large-mobile"
                        onClick={() => selectBatchForAttempt(b)}
                      >
                        Mở đề &amp; Chụp bài nộp
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : receiptResult ? (
            /* MÀN HÌNH BIÊN NHẬN SAU KHI MÁY CHỦ XÁC NHẬN ĐÃ LƯU ĐỦ ẢNH LÊN DRIVE */
            <div className="card" role="status">
              <div className="alert alert-success" style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', fontSize: '1.08rem' }}>
                <CheckCircle2 size={26} aria-hidden="true" />
                <strong>ĐÃ NỘP BÀI THÀNH CÔNG (Lần {receiptResult.version_no})</strong>
              </div>
              <p>
                Đề bài: <strong>{activeBatch.display_title}</strong>
              </p>
              <p>
                Mã bài nộp của em: <code>{receiptResult.submission_code}</code>
              </p>
              <p>
                Mã biên nhận nộp bài: <strong style={{ fontSize: '1.15rem', color: 'var(--primary)' }}>{receiptResult.receipt_code}</strong>
              </p>
              <p className="hint">
                Thời gian máy chủ ghi nhận (Giờ VN): {formatVnDateTime(receiptResult.submitted_at)} • Số trang đã lưu Drive: {receiptResult.page_count} trang
              </p>
              {receiptResult.identity_status === 'CHO_XAC_MINH_DANH_TINH' ? (
                <div className="alert alert-warning">
                  Bài nộp đang ở trạng thái <strong>Chờ xác minh danh tính</strong> vì em nộp không qua tài khoản đăng nhập. Sau khi thầy/cô xác minh sẽ cấp mã xem điểm riêng cho em.
                </div>
              ) : null}
              <div className="alert alert-info">
                Lưu ý bảo mật: Mã biên nhận <code>{receiptResult.receipt_code}</code> chỉ xác nhận em đã nộp đủ ảnh lên máy chủ, <strong>không phải mã mở điểm</strong>. Khi thầy/cô công bố, em vào mục <strong>Bài của em</strong> để xem kết quả.
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem' }}>
                {activeBatch.allow_resubmit ? (
                  <button type="button" className="btn btn-secondary" onClick={startNewResubmissionAttempt}>
                    Nộp lại bản mới (Tạo lần nộp tiếp theo, giữ nguyên lần cũ)
                  </button>
                ) : null}
                <button type="button" className="btn btn-primary" onClick={() => setActiveBatch(null)}>
                  Quay lại danh sách đề
                </button>
              </div>
            </div>
          ) : (
            /* MÀN HÌNH XEM ĐỀ GỐC & CHỤP TỪNG TRANG NỘP BÀI */
            <form onSubmit={handleSubmitEntireAssignment} className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.75rem' }}>
                <span className="pill pill-blue">Mã đợt: {activeBatch.batch_code}</span>
                <button type="button" className="btn btn-ghost" onClick={() => setActiveBatch(null)}>
                  Đổi đề khác
                </button>
              </div>

              <h2>{activeBatch.display_title}</h2>
              <p className="hint" style={{ marginTop: 0 }}>
                {activeBatch.chapter_title} → {activeBatch.lesson_title}
              </p>

              <div className="alert alert-info">
                <div>• Khối {activeBatch.grade} — Lớp: <strong>{activeBatch.class_name}</strong></div>
                <div>• Hạn nộp (Giờ Việt Nam): <strong>{formatVnDateTime(activeBatch.due_at_iso)}</strong> {activeBatch.is_past_due ? '(Đã quá hạn)' : ''}</div>
                <div>• Số trang bài làm dự kiến: <strong>{activeBatch.expected_pages} trang</strong></div>
              </div>

              {!activeBatch.drive_ready ? (
                <div className="alert alert-danger" role="alert">
                  <strong>Chưa sẵn sàng nhận bài:</strong> Kho thư mục lưu trữ của đợt này chưa sẵn sàng hoặc đợt đã đóng. Vui lòng báo giáo viên kiểm tra.
                </div>
              ) : null}

              {/* Tệp đề gốc được giáo viên duyệt cho phép học sinh xem */}
              {activeBatch.visible_files && activeBatch.visible_files.length > 0 ? (
                <div style={{ marginBottom: '1.25rem', padding: '0.85rem', background: 'var(--bg-subtle)', borderRadius: '10px' }}>
                  <strong>Tệp đề gốc (giữ nguyên công thức &amp; hình vẽ):</strong>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '0.5rem' }}>
                    {activeBatch.visible_files.map((vf: any) => (
                      <a
                        key={vf.id}
                        className="btn btn-secondary"
                        href={`/api/student/batches/${encodeURIComponent(activeBatch.batch_code)}/files/${vf.id}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <FileText size={18} aria-hidden="true" /> Xem tệp đề: {vf.filename}
                      </a>
                    ))}
                  </div>
                </div>
              ) : null}

              {/* Nếu chưa đăng nhập học sinh và giáo viên cho phép nhập tay họ tên/lớp */}
              {!student ? (
                activeBatch.allow_unlisted_student ? (
                  <fieldset style={{ border: '1.5px solid var(--border)', borderRadius: '10px', padding: '0.9rem', marginBottom: '1rem' }}>
                    <legend style={{ fontWeight: 700, padding: '0 0.4rem' }}>
                      Thông tin người nộp (Chế độ chờ giáo viên xác minh danh tính)
                    </legend>
                    <div className="field">
                      <label htmlFor={`${formUid}-claim-name`}>Họ và tên đầy đủ của em *</label>
                      <input
                        id={`${formUid}-claim-name`}
                        name="claimed_full_name"
                        type="text"
                        required
                        autoComplete="name"
                        value={claimedName}
                        onChange={(e) => setClaimedName(e.target.value)}
                      />
                    </div>
                    <div className="field" style={{ marginBottom: 0 }}>
                      <label htmlFor={`${formUid}-claim-class`}>Lớp *</label>
                      <input
                        id={`${formUid}-claim-class`}
                        name="claimed_class_name"
                        type="text"
                        required
                        value={claimedClass}
                        onChange={(e) => setClaimedClass(e.target.value)}
                      />
                    </div>
                  </fieldset>
                ) : (
                  <div className="alert alert-warning">
                    Đề này yêu cầu em <strong>Đăng nhập tài khoản Học sinh</strong> ở khung phía trên trước khi nộp bài.
                  </div>
                )
              ) : null}

              {/* Phần nhập đáp án Trắc nghiệm / Đúng-Sai / Trả lời ngắn trực tiếp (nếu đề có cấu hình khóa) */}
              {activeBatch.objective_questions && activeBatch.objective_questions.length > 0 ? (
                <fieldset style={{ border: '1.5px solid var(--border)', borderRadius: '10px', padding: '0.9rem', marginBottom: '1.1rem' }}>
                  <legend style={{ fontWeight: 700, padding: '0 0.4rem' }}>
                    Nhập đáp án Trắc nghiệm / Đúng-Sai / Đáp số ngắn (nếu có)
                  </legend>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem' }}>
                    {activeBatch.objective_questions.map((q: any) => (
                      <div key={q.id} style={{ padding: '0.6rem', background: 'var(--bg-subtle)', borderRadius: '8px' }}>
                        <div style={{ fontWeight: 700, marginBottom: '0.35rem' }}>
                          {q.label} ({q.max_points}đ)
                        </div>
                        {q.type === 'MCQ' ? (
                          <div style={{ display: 'flex', gap: '0.5rem' }}>
                            {['A', 'B', 'C', 'D'].map((opt) => (
                              <label key={opt} className="checkbox-row" style={{ flex: 1, justifyContent: 'center', border: '1px solid var(--border)', borderRadius: '8px', background: '#fff' }}>
                                <input
                                  type="radio"
                                  name={`mcq-${q.id}`}
                                  checked={directAnswers[q.id] === opt}
                                  onChange={() => setDirectAnswers((prev) => ({ ...prev, [q.id]: opt }))}
                                />
                                <strong>{opt}</strong>
                              </label>
                            ))}
                          </div>
                        ) : q.type === 'TRUE_FALSE' ? (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem' }}>
                            {(q.sub_codes || ['a', 'b', 'c', 'd']).map((sc: string) => (
                              <div key={sc} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                                <span>Ý {sc})</span>
                                <select
                                  aria-label={`${q.label} ý ${sc}`}
                                  value={(directAnswers[q.id] || {})[sc] || ''}
                                  onChange={(e) =>
                                    setDirectAnswers((prev) => ({
                                      ...prev,
                                      [q.id]: { ...(prev[q.id] || {}), [sc]: e.target.value },
                                    }))
                                  }
                                  style={{ padding: '0.35rem', minBlockSize: '40px' }}
                                >
                                  <option value="">-- Chọn --</option>
                                  <option value="D">Đúng</option>
                                  <option value="S">Sai</option>
                                </select>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <input
                            type="text"
                            aria-label={`Đáp số ${q.label}`}
                            value={directAnswers[q.id] || ''}
                            onChange={(e) => setDirectAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                            style={{ inlineSize: '100%', padding: '0.5rem', border: '1px solid var(--border-strong)' }}
                          />
                        )}
                      </div>
                    ))}
                  </div>
                </fieldset>
              ) : null}

              {/* Nút lớn chụp từng trang hoặc chọn ảnh có sẵn */}
              <h3>
                Ảnh bài làm ({pages.length} / {activeBatch.expected_pages} trang dự kiến)
                {versionNo ? (
                  <span className="pill pill-amber" style={{ marginLeft: '0.5rem' }}>
                    Phiên tải Lần {versionNo} ({submissionCode})
                  </span>
                ) : null}
              </h3>

              <input
                ref={cameraInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                hidden
                onChange={(e) => {
                  handleAddFiles(e.target.files);
                  e.target.value = '';
                }}
              />
              <input
                ref={galleryInputRef}
                type="file"
                accept="image/*"
                multiple
                hidden
                onChange={(e) => {
                  handleAddFiles(e.target.files);
                  e.target.value = '';
                }}
              />
              <input
                ref={replaceInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                hidden
                onChange={(e) => {
                  handleReplaceSingleFile(e.target.files);
                  e.target.value = '';
                }}
              />

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem', marginBottom: '1rem' }}>
                <button
                  type="button"
                  className="btn btn-primary btn-large-mobile"
                  onClick={() => cameraInputRef.current?.click()}
                >
                  <Camera size={22} aria-hidden="true" /> Chụp trang tiếp theo
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-large-mobile"
                  onClick={() => galleryInputRef.current?.click()}
                >
                  <ImagePlus size={22} aria-hidden="true" /> Chọn ảnh có sẵn trong máy
                </button>
              </div>

              {/* Danh sách trang đã chọn: xoay, đổi thứ tự, chụp lại, xóa & hiện tiến độ từng trang */}
              {pages.length > 0 ? (
                <div className="page-grid">
                  {pages.map((p, idx) => (
                    <div key={p.uid} className="page-card">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <strong>Trang {idx + 1}</strong>
                        {p.uploadStatus === 'saved' ? (
                          <span className="pill pill-green">Đã lưu Drive</span>
                        ) : p.uploadStatus === 'uploading' ? (
                          <span className="pill pill-blue">Đang tải...</span>
                        ) : p.uploadStatus === 'error' ? (
                          <span className="pill pill-red">Lỗi tải</span>
                        ) : (
                          <span className="pill pill-slate">Chờ gửi</span>
                        )}
                      </div>

                      <div className="page-preview-box">
                        <img
                          src={p.previewUrl}
                          alt={`Xem trước trang ${idx + 1}`}
                          style={{ transform: `rotate(${p.rotationDeg}deg)` }}
                        />
                      </div>

                      {p.warnings.map((w, wi) => (
                        <div key={wi} className="alert alert-warning" style={{ margin: 0, padding: '0.45rem 0.6rem', fontSize: '0.82rem' }}>
                          <AlertTriangle size={14} aria-hidden="true" /> {w}
                        </div>
                      ))}

                      {p.errorMsg ? (
                        <div className="alert alert-danger" style={{ margin: 0, padding: '0.45rem 0.6rem', fontSize: '0.82rem' }}>
                          {p.errorMsg}
                          <div style={{ marginTop: '0.35rem' }}>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              style={{ minBlockSize: '38px', fontSize: '0.85rem' }}
                              onClick={() => handleRetryOnePage(idx)}
                            >
                              <RefreshCw size={14} aria-hidden="true" /> Thử lại trang {idx + 1}
                            </button>
                          </div>
                        </div>
                      ) : null}

                      <div className="page-actions">
                        <button
                          type="button"
                          className="btn btn-ghost"
                          title="Xoay 90 độ"
                          onClick={() => rotateSlot(idx)}
                        >
                          <RotateCw size={16} aria-hidden="true" /> Xoay
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={idx === 0}
                          aria-label={`Đưa trang ${idx + 1} lên trước`}
                          onClick={() => moveSlot(idx, -1)}
                        >
                          <ArrowUp size={16} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={idx === pages.length - 1}
                          aria-label={`Đưa trang ${idx + 1} xuống sau`}
                          onClick={() => moveSlot(idx, 1)}
                        >
                          <ArrowDown size={16} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          onClick={() => {
                            setReplaceIndex(idx);
                            replaceInputRef.current?.click();
                          }}
                        >
                          Chụp lại
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          style={{ color: 'var(--danger)' }}
                          aria-label={`Xóa trang ${idx + 1}`}
                          onClick={() => removeSlot(idx)}
                        >
                          <Trash2 size={16} aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}

              {/* Tùy chọn xác nhận mặt sau để trống: CHỈ HIỆN khi giáo viên bật require_two_sided + allow_blank_back_confirm */}
              {activeBatch.require_two_sided && activeBatch.allow_blank_back_confirm ? (
                <label className="checkbox-row" style={{ background: 'var(--bg-subtle)', padding: '0.65rem 0.85rem', borderRadius: '10px', marginBottom: '0.85rem' }}>
                  <input
                    type="checkbox"
                    checked={blankBackConfirmed}
                    onChange={(e) => setBlankBackConfirmed(e.target.checked)}
                  />
                  <span>Em xác nhận mặt sau của tờ giấy bài làm để trống (không có lời giải).</span>
                </label>
              ) : null}

              {/* Cảnh báo nếu số trang ít hơn dự kiến */}
              {pages.length > 0 && isShortOnPages ? (
                <div className="alert alert-warning">
                  <strong>Nhắc thiếu trang:</strong> Đề dự kiến {activeBatch.expected_pages} trang nhưng em mới chọn {pages.length} trang. Hãy chụp thêm cho đủ, hoặc ghi rõ lý do bên dưới nếu bài làm của em ngắn hơn dự kiến:
                  <div className="field" style={{ marginTop: '0.5rem', marginBottom: 0 }}>
                    <label htmlFor={`${formUid}-missing-note`}>Lý do nộp ít hơn {activeBatch.expected_pages} trang *</label>
                    <input
                      id={`${formUid}-missing-note`}
                      type="text"
                      required
                      value={missingPageNote}
                      onChange={(e) => setMissingPageNote(e.target.value)}
                    />
                  </div>
                </div>
              ) : null}

              <button
                type="submit"
                className="btn btn-primary btn-large-mobile"
                disabled={submittingAll || !activeBatch.drive_ready}
              >
                {submittingAll
                  ? 'Đang tải từng trang & đồng bộ Drive...'
                  : `Hoàn tất nộp cả bài (${pages.length} trang)`}
              </button>
            </form>
          )}
        </>
      ) : (
        /* TAB BÀI CỦA EM - CHỈ XEM BẰNG TÀI KHOẢN ĐÃ XÁC MINH HOẶC MÃ XEM RIÊNG GIÁO VIÊN CẤP */
        <div className="card">
          <h2>Bài của em (Điểm, Nhận xét &amp; PDF đã chấm)</h2>
          <p className="hint">
            Bảo mật máy chủ: Điểm nháp chưa công bố sẽ không hiển thị. Không dùng Họ tên/Lớp hay Mã biên nhận (BN-...) để mở bài.
          </p>

          {lookupError ? (
            <div className="alert alert-danger" role="alert">
              {lookupError}
            </div>
          ) : null}

          {student ? (
            <div style={{ marginBottom: '1.25rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem' }}>
                <strong>Danh sách bài đã nộp của {student.full_name}:</strong>
                <button type="button" className="btn btn-secondary" onClick={loadMySubmissionsList}>
                  <RefreshCw size={16} aria-hidden="true" /> Làm mới
                </button>
              </div>
              {mySubmissions.length === 0 ? (
                <div className="alert alert-info">Tài khoản của em chưa có bài nộp hoàn tất nào.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                  {mySubmissions.map((item) => (
                    <div
                      key={item.submission_code}
                      style={{ border: '1.5px solid var(--border)', borderRadius: '10px', padding: '0.85rem' }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem' }}>
                        <strong>{item.display_title}</strong>
                        <span className={`pill ${item.is_published ? 'pill-green' : 'pill-slate'}`}>
                          {item.student_facing_status}
                        </span>
                      </div>
                      <div className="hint">
                        Mã bài: <code>{item.submission_code}</code> • Phiên bản: Lần {item.version_no} • Nộp lúc: {formatVnDateTime(item.submitted_at)}
                      </div>
                      {item.is_published ? (
                        <div style={{ marginTop: '0.6rem' }}>
                          <div style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--success)' }}>
                            Điểm chính thức: {item.official_score} đ
                          </div>
                          {item.teacher_comment ? (
                            <p style={{ margin: '0.35rem 0' }}>Nhận xét: {item.teacher_comment}</p>
                          ) : null}
                          <button
                            type="button"
                            className="btn btn-primary"
                            onClick={() => handleViewSinglePublishedWork(item.submission_code, '')}
                          >
                            <Eye size={18} aria-hidden="true" /> Mở chi tiết &amp; PDF bài đã chấm
                          </button>
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}

          <hr style={{ border: 0, borderTop: '1px solid var(--border)', margin: '1rem 0' }} />

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleViewSinglePublishedWork(lookupSubCode, lookupPrivateToken);
            }}
          >
            <h3>Tra cứu bằng Mã xem bài riêng do Giáo viên cấp</h3>
            <div className="field">
              <label htmlFor={`${formUid}-sub-code`}>Mã bài nộp (BAI_...) *</label>
              <input
                id={`${formUid}-sub-code`}
                type="text"
                required
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={lookupSubCode}
                onChange={(e) => setLookupSubCode(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor={`${formUid}-view-tok`}>Mã xem bài riêng (XEM-XXXX-XXXX-XXXX) *</label>
              <input
                id={`${formUid}-view-tok`}
                type="text"
                required={!student}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={lookupPrivateToken}
                onChange={(e) => setLookupPrivateToken(e.target.value)}
              />
              <span className="hint">Mã này do giáo viên cấp riêng sau khi xác minh danh tính (không phải mã biên nhận BN-...).</span>
            </div>
            <button type="submit" className="btn btn-primary btn-large-mobile">
              Mở bài của em
            </button>
          </form>

          {viewedResult ? (
            <div style={{ marginTop: '1.25rem', borderTop: '2px solid var(--primary)', paddingTop: '1rem' }}>
              <h3>Kết quả bài: {viewedResult.display_title}</h3>
              <p className="hint">
                Học sinh: <strong>{viewedResult.student_name}</strong> ({viewedResult.class_name}) • Lần nộp {viewedResult.version_no}
              </p>
              {!viewedResult.is_published ? (
                <div className="alert alert-info">
                  <strong>{viewedResult.student_facing_status}:</strong> Thầy/cô đang chấm hoặc đối soát. Khi công bố chính thức, điểm và tệp PDF đã chấm sẽ hiển thị tại đây.
                </div>
              ) : (
                <>
                  <div className="alert alert-success">
                    <div style={{ fontSize: '1.35rem', fontWeight: 800 }}>
                      Điểm chính thức: {viewedResult.official_score} điểm
                    </div>
                    <div>Công bố lúc (Giờ VN): {formatVnDateTime(viewedResult.published_at)}</div>
                    {viewedResult.teacher_comment ? (
                      <div style={{ marginTop: '0.5rem' }}>
                        <strong>Nhận xét của thầy/cô:</strong> {viewedResult.teacher_comment}
                      </div>
                    ) : null}
                  </div>
                  {viewedResult.has_graded_pdf ? (
                    <div>
                      <a
                        className="btn btn-primary btn-large-mobile"
                        href={`/api/student/my-submissions/${encodeURIComponent(viewedResult.submission_code)}/graded-pdf${
                          viewedResult.usedToken
                            ? `?view_token=${encodeURIComponent(viewedResult.usedToken)}`
                            : ''
                        }`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <FileText size={20} aria-hidden="true" /> Mở / Tải PDF bài đã chấm của em
                      </a>
                    </div>
                  ) : null}
                </>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
};
