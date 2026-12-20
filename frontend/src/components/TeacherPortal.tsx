import React, { useEffect, useId, useRef, useState } from 'react';
import {
  CheckSquare,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  FolderSync,
  LogOut,
  Plus,
  Send,
  Settings,
  Upload,
  Users,
  AlertCircle,
} from 'lucide-react';
import { apiFetch, formatVnDateTime, GRADING_STATUS_LABELS, type HealthInfo } from '../api';
import { TeacherGradingWorkspace } from './TeacherGradingWorkspace';

interface TeacherPortalProps {
  teacher: HealthInfo['teacher'];
  onAuthChanged: () => void;
}

export const TeacherPortal: React.FC<TeacherPortalProps> = ({ teacher, onAuthChanged }) => {
  const uid = useId();
  const [username, setUsername] = useState('gv_anphuc_pilot');
  const [password, setPassword] = useState('');
  const [loginErr, setLoginErr] = useState('');

  const [activeTab, setActiveTab] = useState<'import' | 'batches' | 'grading' | 'roster_drive'>('import');
  const [banner, setBanner] = useState<{ type: 'info' | 'success' | 'warning' | 'danger'; text: string } | null>(null);

  // Tab 1: Tải tài liệu & phân loại theo chương/bài
  const [docSubject, setDocSubject] = useState('Toán');
  const [docGrade, setDocGrade] = useState('6');
  const [docBookSource, setDocBookSource] = useState('Kết nối tri thức');
  const [docFile, setDocFile] = useState<File | null>(null);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [uploadedDoc, setUploadedDoc] = useState<any | null>(null);
  const [suggestions, setSuggestions] = useState<any[]>([]);
  const [duplicateBatches, setDuplicateBatches] = useState<any[]>([]);
  const [isDuplicateAlert, setIsDuplicateAlert] = useState(false);
  const [selectedSuggestionIds, setSelectedSuggestionIds] = useState<number[]>([]);

  // Cấu hình tạo đợt khi duyệt dòng gợi ý
  const [batchClass, setBatchClass] = useState('6A1');
  const [batchType, setBatchType] = useState<'BTVN' | 'KT_ANH'>('BTVN');
  const [batchDueLocal, setBatchDueLocal] = useState(() => {
    const d = new Date(Date.now() + 3 * 86400_000);
    return d.toISOString().slice(0, 16);
  });
  const [batchExpectedPages, setBatchExpectedPages] = useState(2);
  const [batchTwoSided, setBatchTwoSided] = useState(false);
  const [batchBlankBackOk, setBatchBlankBackOk] = useState(false);
  const [batchAllowResubmit, setBatchAllowResubmit] = useState(true);
  const [batchAllowLate, setBatchAllowLate] = useState(true);
  const [batchAllowUnlisted, setBatchAllowUnlisted] = useState(true);
  const [batchStudentViewDoc, setBatchStudentViewDoc] = useState(true);
  const [batchGradingMode, setBatchGradingMode] = useState<'AUTO_KEY' | 'MANUAL_PHOTO' | 'HYBRID'>('HYBRID');
  const [rubricJsonText, setRubricJsonText] = useState(
    JSON.stringify(
      {
        questions: [
          { id: 'C1', label: 'Câu 1 (TN)', type: 'MCQ', correct_answer: 'B', max_points: 1.0 },
          {
            id: 'C2',
            label: 'Câu 2 (Đúng/Sai - thang không cộng đều)',
            type: 'TRUE_FALSE',
            sub_answers: { a: 'D', b: 'S', c: 'D', d: 'D' },
            scoring_rule: 'gdpt2018_non_uniform',
            max_points: 1.0,
          },
          { id: 'C3', label: 'Câu 3 (Đáp số ngắn)', type: 'SHORT_ANSWER', correct_answer: '0,5', max_points: 1.0 },
          { id: 'TL1', label: 'Bài Tự luận (chấm trên ảnh)', type: 'ESSAY', max_points: 7.0 },
        ],
      },
      null,
      2
    )
  );

  // Dialog thêm danh mục Chương/Bài mới
  const catalogDialogRef = useRef<HTMLDialogElement>(null);
  const [newChNo, setNewChNo] = useState(4);
  const [newChTitle, setNewChTitle] = useState('');
  const [newLesNo, setNewLesNo] = useState(1);
  const [newLesTitle, setNewLesTitle] = useState('');

  // Tab 2: Danh sách Đợt
  const [batches, setBatches] = useState<any[]>([]);

  // Tab 3: Dashboard chấm bài & lọc Excel
  const [filterGrade, setFilterGrade] = useState('');
  const [filterClass, setFilterClass] = useState('');
  const [filterBatchCode, setFilterBatchCode] = useState('');
  const [dashboard, setDashboard] = useState<any | null>(null);
  const [activeSubmissionToGrade, setActiveSubmissionToGrade] = useState<string | null>(null);

  // Tab 4: Danh sách lớp & Cấu hình Drive / Tín hiệu chấm tức thì
  const [students, setStudents] = useState<any[]>([]);
  const [sysConfig, setSysConfig] = useState<any | null>(null);

  useEffect(() => {
    if (teacher) {
      loadCatalog(docSubject, docGrade, docBookSource);
      loadBatches();
      loadDashboard();
      loadStudents();
      loadSystemConfig();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teacher]);

  async function handleTeacherLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginErr('');
    try {
      await apiFetch('/api/auth/teacher/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });
      setPassword('');
      onAuthChanged();
    } catch (err: any) {
      setLoginErr(err.message);
    }
  }

  async function handleTeacherLogout() {
    await apiFetch('/api/auth/teacher/logout', { method: 'POST' });
    onAuthChanged();
  }

  async function loadCatalog(subj: string, gr: string, book: string) {
    try {
      const res = await apiFetch(
        `/api/teacher/catalog?subject=${encodeURIComponent(subj)}&grade=${encodeURIComponent(gr)}&book_source=${encodeURIComponent(book)}`
      );
      setCatalog(res.items || []);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function loadBatches() {
    try {
      const res = await apiFetch('/api/teacher/batches');
      setBatches(res.batches || []);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function loadDashboard() {
    try {
      const qs = new URLSearchParams();
      if (filterGrade) qs.set('grade', filterGrade);
      if (filterClass) qs.set('class_name', filterClass);
      if (filterBatchCode) qs.set('batch_code', filterBatchCode);
      const res = await apiFetch(`/api/teacher/dashboard?${qs.toString()}`);
      setDashboard(res);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function loadStudents() {
    try {
      const res = await apiFetch('/api/teacher/students');
      setStudents(res.students || []);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function loadSystemConfig() {
    try {
      const res = await apiFetch('/api/teacher/system-config');
      setSysConfig(res);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleUploadDocument(forceNew: boolean) {
    if (!docFile) {
      setBanner({ type: 'warning', text: 'Hãy chọn tệp Word (.docx), PDF hoặc TXT trước.' });
      return;
    }
    setBanner(null);
    const fd = new FormData();
    fd.append('subject', docSubject);
    fd.append('grade', docGrade);
    fd.append('book_source', docBookSource);
    fd.append('force_new_analysis', String(forceNew));
    fd.append('file', docFile);
    try {
      const res = await apiFetch('/api/teacher/documents/upload', {
        method: 'POST',
        body: fd,
      });
      setUploadedDoc(res.document);
      setSuggestions(res.suggestions || []);
      setDuplicateBatches(res.existing_batches_from_same_file || []);
      setIsDuplicateAlert(Boolean(res.duplicate_detected && !forceNew));
      const autoMatched = (res.suggestions || [])
        .filter((s: any) => s.catalog_id)
        .map((s: any) => s.id);
      setSelectedSuggestionIds(autoMatched);
      await loadCatalog(docSubject, docGrade, docBookSource);
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleAssignCatalogToSuggestion(sugId: number, catIdStr: string) {
    if (!catIdStr) return;
    try {
      const res = await apiFetch(`/api/teacher/suggestions/${sugId}`, {
        method: 'PATCH',
        body: JSON.stringify({ catalog_id: Number(catIdStr) }),
      });
      setSuggestions((prev) => prev.map((s) => (s.id === sugId ? res.suggestion : s)));
      setSelectedSuggestionIds((prev) => (prev.includes(sugId) ? prev : [...prev, sugId]));
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleEditSheetTitle(sugId: number, newTitle: string) {
    setSuggestions((prev) =>
      prev.map((s) => (s.id === sugId ? { ...s, detected_sheet_title: newTitle } : s))
    );
    try {
      await apiFetch(`/api/teacher/suggestions/${sugId}`, {
        method: 'PATCH',
        body: JSON.stringify({ detected_sheet_title: newTitle }),
      });
    } catch {
      // ignore transient blur error
    }
  }

  async function handleApproveAndCreateBatches() {
    if (!uploadedDoc || selectedSuggestionIds.length === 0) {
      setBanner({ type: 'warning', text: 'Hãy tích chọn ít nhất 1 dòng đã phân loại Chương/Bài để duyệt tạo bài.' });
      return;
    }
    let parsedRubric = {};
    try {
      parsedRubric = rubricJsonText.trim() ? JSON.parse(rubricJsonText) : {};
    } catch {
      setBanner({ type: 'danger', text: 'Khung JSON đáp án/thang điểm chưa đúng cú pháp JSON.' });
      return;
    }

    const items = suggestions
      .filter((s) => selectedSuggestionIds.includes(s.id))
      .map((s) => ({
        suggestion_id: s.id,
        display_title: s.detected_sheet_title || s.detected_lesson || uploadedDoc.original_filename,
        assignment_type: batchType,
        class_name: batchClass,
        due_at_iso: `${batchDueLocal}:00+07:00`,
        expected_pages: batchExpectedPages,
        require_two_sided: batchTwoSided,
        allow_blank_back_confirm: batchTwoSided && batchBlankBackOk,
        allow_resubmit: batchAllowResubmit,
        allow_late: batchAllowLate,
        allow_unlisted_student: batchAllowUnlisted,
        public_list_enabled: true,
        grading_mode: batchGradingMode,
        allow_student_view_source_doc: batchStudentViewDoc,
        rubric: parsedRubric,
      }));

    try {
      const res = await apiFetch('/api/teacher/documents/approve-and-create-batches', {
        method: 'POST',
        body: JSON.stringify({
          document_id: uploadedDoc.id,
          items,
        }),
      });
      const failedDrive = (res.created_batches || []).filter((b: any) => b.drive_status !== 'SAN_SANG');
      if (failedDrive.length > 0) {
        setBanner({
          type: 'warning',
          text: `Đã tạo ${res.created_batches.length} đợt, nhưng ${failedDrive.length} đợt gặp lỗi Drive (đang ở trạng thái 'Chưa sẵn sàng nhận bài' — thầy có thể bấm Thử lại mà không tạo trùng folder).`,
        });
      } else {
        setBanner({
          type: 'success',
          text: `Đã duyệt & tạo thành công ${res.created_batches.length} đợt bài cùng đầy đủ 5 thư mục con trên kho Drive thử Studio_BTVN_Pilot!`,
        });
      }
      await loadBatches();
      await loadDashboard();
      setActiveTab('batches');
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleRetryDrive(batchCode: string) {
    try {
      const res = await apiFetch(`/api/teacher/batches/${encodeURIComponent(batchCode)}/retry-drive`, {
        method: 'POST',
      });
      if (res.ok) {
        setBanner({ type: 'success', text: `Đã đồng bộ thành công cây thư mục Drive cho đợt ${batchCode} (không tạo trùng).` });
      } else {
        setBanner({ type: 'danger', text: `Drive vẫn báo lỗi: ${res.error}` });
      }
      await loadBatches();
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleRenameBatchDisplayTitle(batchCode: string, currentTitle: string) {
    const next = window.prompt('Đặt tên hiển thị mới (KHÔNG sinh thêm thư mục mới trên Drive):', currentTitle);
    if (!next || next.trim() === currentTitle) return;
    try {
      await apiFetch(`/api/teacher/batches/${encodeURIComponent(batchCode)}`, {
        method: 'PATCH',
        body: JSON.stringify({ display_title: next.trim() }),
      });
      setBanner({ type: 'success', text: 'Đã đổi tên hiển thị đợt bài (giữ nguyên cây thư mục Drive hiện có).' });
      await loadBatches();
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleAddCatalogSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiFetch('/api/teacher/catalog', {
        method: 'POST',
        body: JSON.stringify({
          subject: docSubject,
          grade: docGrade,
          book_source: docBookSource,
          chapter_no: newChNo,
          chapter_title: newChTitle,
          lesson_no: newLesNo,
          lesson_title: newLesTitle,
        }),
      });
      catalogDialogRef.current?.close();
      setNewChTitle('');
      setNewLesTitle('');
      await loadCatalog(docSubject, docGrade, docBookSource);
      setBanner({ type: 'success', text: 'Đã thêm mục Chương/Bài vào danh mục chuẩn.' });
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleImportRoster(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    try {
      const res = await apiFetch('/api/teacher/students/import', { method: 'POST', body: fd });
      setBanner({
        type: 'success',
        text: `Đã nhập danh sách lớp thành công: Thêm mới ${res.inserted}, Cập nhật ${res.updated} (Tổng ${res.total} học sinh).`,
      });
      await loadStudents();
      await loadDashboard();
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    } finally {
      e.target.value = '';
    }
  }

  async function handleImportExternalGrades(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (!filterBatchCode) {
      setBanner({ type: 'warning', text: 'Hãy chọn cụ thể 1 Mã đợt trong bộ lọc trước khi nhập bảng điểm đối soát ngoài.' });
      e.target.value = '';
      return;
    }
    const fd = new FormData();
    fd.append('file', f);
    try {
      const res = await apiFetch(
        `/api/teacher/batches/${encodeURIComponent(filterBatchCode)}/import-external-grades`,
        { method: 'POST', body: fd }
      );
      setBanner({
        type: res.sent_to_review_queue > 0 ? 'warning' : 'success',
        text: `Đối soát đợt ${filterBatchCode}: Khớp hợp lệ ${res.accepted_to_reconciled} bài (chuyển Đã đối soát); Đưa vào Cần xem lại ${res.sent_to_review_queue} dòng lỗi/lệch mã.`,
      });
      await loadDashboard();
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    } finally {
      e.target.value = '';
    }
  }

  async function handlePublishBatchApproved() {
    if (!filterBatchCode) {
      setBanner({ type: 'warning', text: 'Vui lòng chọn Mã đợt cần công bố hàng loạt ở thanh lọc.' });
      return;
    }
    try {
      const res = await apiFetch(
        `/api/teacher/batches/${encodeURIComponent(filterBatchCode)}/publish-approved`,
        { method: 'POST' }
      );
      setBanner({
        type: 'success',
        text: `Đã công bố ${res.published_count} bài đủ điều kiện của đợt ${filterBatchCode} (${res.skipped.length} bài giữ lại vì chưa xác minh hoặc còn Cần xem lại).`,
      });
      await loadDashboard();
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  async function handleUpdateRuntimeConfig(patch: Record<string, any>) {
    try {
      await apiFetch('/api/teacher/system-config', {
        method: 'PATCH',
        body: JSON.stringify(patch),
      });
      await loadSystemConfig();
      setBanner({ type: 'success', text: 'Đã cập nhật cấu hình máy chủ thử nghiệm.' });
    } catch (err: any) {
      setBanner({ type: 'danger', text: err.message });
    }
  }

  if (!teacher) {
    return (
      <div className="student-narrow">
        <form onSubmit={handleTeacherLogin} className="card" aria-labelledby={`${uid}-tlogin-h`}>
          <h2 id={`${uid}-tlogin-h`}>Đăng nhập Khu vực Giáo viên</h2>
          <p className="hint">
            Tài khoản thử nghiệm mặc định: <code>gv_anphuc_pilot</code> / Mật khẩu: <code>AnPhuc@Pilot2026</code>
          </p>
          {loginErr ? <div className="alert alert-danger" role="alert">{loginErr}</div> : null}
          <div className="field">
            <label htmlFor={`${uid}-tu`}>Tài khoản Giáo viên *</label>
            <input
              id={`${uid}-tu`}
              type="text"
              required
              autoComplete="username"
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor={`${uid}-tp`}>Mật khẩu *</label>
            <input
              id={`${uid}-tp`}
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary btn-large-mobile">
            Đăng nhập Giáo viên
          </button>
        </form>
      </div>
    );
  }

  if (activeSubmissionToGrade) {
    return (
      <TeacherGradingWorkspace
        submissionCode={activeSubmissionToGrade}
        rosterStudents={students}
        onClose={() => setActiveSubmissionToGrade(null)}
        onUpdated={loadDashboard}
      />
    );
  }

  const excelQuery = new URLSearchParams();
  if (filterGrade) excelQuery.set('grade', filterGrade);
  if (filterClass) excelQuery.set('class_name', filterClass);
  if (filterBatchCode) excelQuery.set('batch_code', filterBatchCode);
  excelQuery.set('save_to_drive', 'true');

  return (
    <div>
      {/* Thanh điều hướng Giáo viên */}
      <div className="card" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.6rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
          <button
            type="button"
            className={`btn ${activeTab === 'import' ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => setActiveTab('import')}
          >
            <Upload size={18} aria-hidden="true" /> 1. Nhập tài liệu &amp; Phân Chương/Bài
          </button>
          <button
            type="button"
            className={`btn ${activeTab === 'batches' ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => setActiveTab('batches')}
          >
            <FolderSync size={18} aria-hidden="true" /> 2. Đợt bài &amp; Thư mục Drive ({batches.length})
          </button>
          <button
            type="button"
            className={`btn ${activeTab === 'grading' ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => {
              setActiveTab('grading');
              loadDashboard();
            }}
          >
            <CheckSquare size={18} aria-hidden="true" /> 3. Chấm bài, Đối soát &amp; Xuất Excel
          </button>
          <button
            type="button"
            className={`btn ${activeTab === 'roster_drive' ? 'btn-active' : 'btn-ghost'}`}
            onClick={() => {
              setActiveTab('roster_drive');
              loadSystemConfig();
            }}
          >
            <Settings size={18} aria-hidden="true" /> 4. Danh sách lớp &amp; Cấu hình Drive / Kích hoạt chấm
          </button>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <span className="hint">GV: <strong>{teacher.full_name}</strong></span>
          <button type="button" className="btn btn-secondary" onClick={handleTeacherLogout}>
            <LogOut size={16} aria-hidden="true" /> Thoát
          </button>
        </div>
      </div>

      {banner ? (
        <div className={`alert alert-${banner.type}`} role="status">
          {banner.text}
        </div>
      ) : null}

      {/* TAB 1: NHẬP TÀI LIỆU, PHÂN TÍCH TIÊU ĐỀ & DUYỆT TẠO BÀI */}
      {activeTab === 'import' ? (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.85rem' }}>
            <h2>Tải tài liệu (.docx, .pdf, .txt) &amp; Phân loại theo Chương / Bài đã duyệt</h2>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => catalogDialogRef.current?.showModal()}
            >
              <Plus size={18} aria-hidden="true" /> Thêm Chương/Bài vào danh mục chuẩn
            </button>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '0.75rem', marginBottom: '0.85rem' }}>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor={`${uid}-subj`}>Môn học</label>
              <select
                id={`${uid}-subj`}
                value={docSubject}
                onChange={(e) => {
                  setDocSubject(e.target.value);
                  loadCatalog(e.target.value, docGrade, docBookSource);
                }}
              >
                <option value="Toán">Toán</option>
                <option value="Khoa học tự nhiên">Khoa học tự nhiên</option>
                <option value="Vật lý">Vật lý</option>
              </select>
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor={`${uid}-gr`}>Khối</label>
              <select
                id={`${uid}-gr`}
                value={docGrade}
                onChange={(e) => {
                  setDocGrade(e.target.value);
                  setBatchClass(`${e.target.value}A1`);
                  loadCatalog(docSubject, e.target.value, docBookSource);
                }}
              >
                {['6', '7', '8', '9', '10', '11', '12'].map((g) => (
                  <option key={g} value={g}>
                    Khối {g}
                  </option>
                ))}
              </select>
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor={`${uid}-book`}>Bộ sách / Nguồn chương trình</label>
              <select
                id={`${uid}-book`}
                value={docBookSource}
                onChange={(e) => {
                  setDocBookSource(e.target.value);
                  loadCatalog(docSubject, docGrade, e.target.value);
                }}
              >
                <option value="Kết nối tri thức">Kết nối tri thức</option>
                <option value="Chân trời sáng tạo">Chân trời sáng tạo</option>
                <option value="Cánh diều">Cánh diều</option>
                <option value="Chương trình An Phúc">Chương trình An Phúc</option>
              </select>
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label htmlFor={`${uid}-docf`}>Tệp gốc (.docx, .pdf, .txt)</label>
              <input
                id={`${uid}-docf`}
                type="file"
                accept=".docx,.pdf,.txt"
                onChange={(e) => setDocFile(e.target.files?.[0] || null)}
              />
            </div>
          </div>

          <button type="button" className="btn btn-primary" onClick={() => handleUploadDocument(false)}>
            <Upload size={18} aria-hidden="true" /> Đọc tiêu đề &amp; Đối chiếu danh mục (Chưa tạo thư mục)
          </button>

          {/* Cảnh báo nhập lại cùng một tệp */}
          {isDuplicateAlert ? (
            <div className="alert alert-warning" style={{ marginTop: '1rem' }}>
              <strong>Phát hiện nhập lại cùng tệp gốc (trùng SHA-256):</strong>
              {duplicateBatches.length > 0 ? (
                <ul style={{ margin: '0.4rem 0' }}>
                  {duplicateBatches.map((db) => (
                    <li key={db.batch_code}>
                      Đợt đã tạo: <code>{db.batch_code}</code> — <strong>{db.display_title}</strong> (Lớp {db.class_name}, {db.chapter_title} / {db.lesson_title})
                    </li>
                  ))}
                </ul>
              ) : (
                <div>Tệp này đã từng phân tích trước đây.</div>
              )}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '0.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => setActiveTab('batches')}>
                  Dùng lại đợt đã có
                </button>
                <button type="button" className="btn btn-primary" onClick={() => handleUploadDocument(true)}>
                  Tạo bản phân tích &amp; đợt mới có chủ ý
                </button>
              </div>
            </div>
          ) : null}

          {/* Bảng dòng gợi ý sau phân tích */}
          {uploadedDoc ? (
            <div style={{ marginTop: '1.25rem', borderTop: '1px solid var(--border)', paddingTop: '1rem' }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', marginBottom: '0.75rem' }}>
                <div>
                  <strong>Tệp gốc đã lưu nguyên vẹn:</strong> {uploadedDoc.original_filename}{' '}
                  {uploadedDoc.has_math_or_drawings ? (
                    <span className="pill pill-blue">Phát hiện công thức/hình vẽ — giữ nguyên bản gốc</span>
                  ) : null}
                  {uploadedDoc.is_scan_or_low_text ? (
                    <span className="pill pill-amber">PDF Scan / Ít chữ — Cần phân loại tay</span>
                  ) : null}
                </div>
                <a
                  className="btn btn-secondary"
                  href={`/api/teacher/documents/${uploadedDoc.id}/original`}
                  target="_blank"
                  rel="noreferrer"
                >
                  <FileText size={18} aria-hidden="true" /> Xem tệp gốc
                </a>
              </div>

              <div tabIndex={0} role="region" aria-label="Bảng gợi ý phân loại chương và bài" className="table-wrapper">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Chọn</th>
                      <th>Chương phát hiện</th>
                      <th>Tên bài phát hiện</th>
                      <th>Tên đề / phiếu hiển thị</th>
                      <th>Trang / Vị trí</th>
                      <th>Trạng thái đối chiếu &amp; Chọn tay Chương/Bài</th>
                    </tr>
                  </thead>
                  <tbody>
                    {suggestions.map((s) => {
                      const matched = Boolean(s.catalog_id);
                      return (
                        <tr key={s.id}>
                          <td data-label="Chọn">
                            <input
                              type="checkbox"
                              aria-label={`Chọn dòng ${s.row_order}`}
                              checked={selectedSuggestionIds.includes(s.id)}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setSelectedSuggestionIds((prev) => [...prev, s.id]);
                                } else {
                                  setSelectedSuggestionIds((prev) => prev.filter((id) => id !== s.id));
                                }
                              }}
                              style={{ width: '1.25rem', height: '1.25rem' }}
                            />
                          </td>
                          <td data-label="Chương">{s.detected_chapter || '—'}</td>
                          <td data-label="Tên bài">{s.detected_lesson || '—'}</td>
                          <td data-label="Tên đề/phiếu">
                            <input
                              type="text"
                              aria-label="Tên đề hoặc phiếu hiển thị"
                              value={s.detected_sheet_title || ''}
                              onChange={(e) => handleEditSheetTitle(s.id, e.target.value)}
                              style={{ padding: '0.35rem 0.5rem', minBlockSize: '38px', width: '100%', border: '1px solid var(--border-strong)' }}
                            />
                          </td>
                          <td data-label="Vị trí">{s.location_label}</td>
                          <td data-label="Đối chiếu">
                            <div style={{ marginBottom: '0.35rem' }}>
                              <span className={`pill ${matched ? 'pill-green' : 'pill-red'}`}>
                                {s.match_status === 'DA_KHOP_DANH_MUC'
                                  ? 'Đã khớp danh mục'
                                  : s.match_status === 'DA_CHON_TAY'
                                  ? 'Đã chọn tay'
                                  : 'Cần phân loại'}
                              </span>
                            </div>
                            <div className="hint" style={{ marginBottom: '0.35rem' }}>{s.match_note}</div>
                            <select
                              aria-label="Chọn mục chương/bài chuẩn cho dòng này"
                              value={s.catalog_id || ''}
                              onChange={(e) => handleAssignCatalogToSuggestion(s.id, e.target.value)}
                              style={{ padding: '0.35rem 0.5rem', minBlockSize: '40px', width: '100%' }}
                            >
                              <option value="">-- Chọn Chương / Bài chuẩn --</option>
                              {catalog.map((c) => (
                                <option key={c.id} value={c.id}>
                                  [{c.chapter_code}/{c.lesson_code}] {c.chapter_title} → {c.lesson_title}
                                </option>
                              ))}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Thiết lập thông số đợt giao bài trước khi bấm Duyệt */}
              <div style={{ marginTop: '1.1rem', padding: '1rem', background: 'var(--bg-subtle)', borderRadius: '12px' }}>
                <h3>Thiết lập thông tin giao bài cho các dòng đã chọn</h3>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.75rem' }}>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Loại bài giao</label>
                    <select value={batchType} onChange={(e) => setBatchType(e.target.value as any)}>
                      <option value="BTVN">Bài tập về nhà</option>
                      <option value="KT_ANH">Kiểm tra nộp ảnh</option>
                    </select>
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Lớp nhận bài</label>
                    <input type="text" value={batchClass} onChange={(e) => setBatchClass(e.target.value)} />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Hạn nộp (Giờ Việt Nam GMT+7)</label>
                    <input
                      type="datetime-local"
                      value={batchDueLocal}
                      onChange={(e) => setBatchDueLocal(e.target.value)}
                    />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Số trang dự kiến</label>
                    <input
                      type="number"
                      min={1}
                      max={30}
                      value={batchExpectedPages}
                      onChange={(e) => setBatchExpectedPages(Number(e.target.value))}
                    />
                  </div>
                  <div className="field" style={{ marginBottom: 0 }}>
                    <label>Chế độ chấm</label>
                    <select value={batchGradingMode} onChange={(e) => setBatchGradingMode(e.target.value as any)}>
                      <option value="HYBRID">Kết hợp (Khóa tự động + Chấm ảnh Tự luận)</option>
                      <option value="MANUAL_PHOTO">Chấm ảnh Tự luận 100%</option>
                      <option value="AUTO_KEY">Trắc nghiệm / Đáp số theo khóa</option>
                    </select>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: '0.35rem', marginTop: '0.75rem' }}>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={batchStudentViewDoc}
                      onChange={(e) => setBatchStudentViewDoc(e.target.checked)}
                    />
                    <span>Cho phép học sinh xem tệp đề gốc này</span>
                  </label>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={batchAllowResubmit}
                      onChange={(e) => setBatchAllowResubmit(e.target.checked)}
                    />
                    <span>Cho phép học sinh nộp lại bản mới</span>
                  </label>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={batchAllowLate}
                      onChange={(e) => setBatchAllowLate(e.target.checked)}
                    />
                    <span>Cho phép nộp muộn (gắn cờ nộp muộn)</span>
                  </label>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={batchAllowUnlisted}
                      onChange={(e) => setBatchAllowUnlisted(e.target.checked)}
                    />
                    <span>Cho HS chưa đăng nhập điền tên/lớp (vào Chờ xác minh)</span>
                  </label>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={batchTwoSided}
                      onChange={(e) => setBatchTwoSided(e.target.checked)}
                    />
                    <span>Yêu cầu chụp giấy 2 mặt</span>
                  </label>
                  {batchTwoSided ? (
                    <label className="checkbox-row">
                      <input
                        type="checkbox"
                        checked={batchBlankBackOk}
                        onChange={(e) => setBatchBlankBackOk(e.target.checked)}
                      />
                      <span>Bật tùy chọn cho HS xác nhận mặt sau để trống</span>
                    </label>
                  ) : null}
                </div>

                <details style={{ marginTop: '0.75rem' }}>
                  <summary style={{ cursor: 'pointer', fontWeight: 700 }}>
                    Thiết lập Khóa đáp án &amp; Thang điểm (Trắc nghiệm / Đúng-Sai không cộng đều / Đáp số / Tự luận)
                  </summary>
                  <div className="field" style={{ marginTop: '0.5rem' }}>
                    <textarea
                      rows={8}
                      style={{ fontFamily: 'Consolas, monospace', fontSize: '0.88rem' }}
                      value={rubricJsonText}
                      onChange={(e) => setRubricJsonText(e.target.value)}
                    />
                  </div>
                </details>

                <div style={{ marginTop: '1rem' }}>
                  <button type="button" className="btn btn-primary" onClick={handleApproveAndCreateBatches}>
                    ✅ Duyệt và tạo bài (Tạo cây thư mục Drive &amp; Mở nhận bài)
                  </button>
                </div>
              </div>
            </div>
          ) : null}

          {/* Native Modal Dialog thêm danh mục Chương/Bài */}
          <dialog ref={catalogDialogRef} aria-labelledby={`${uid}-cat-dlg-title`}>
            <h1 id={`${uid}-cat-dlg-title`} style={{ fontSize: '1.25rem' }}>
              Thêm Chương / Bài vào danh mục đã duyệt ({docSubject} Khối {docGrade})
            </h1>
            <form onSubmit={handleAddCatalogSubmit}>
              <div className="field">
                <label>Số thứ tự Chương *</label>
                <input type="number" min={1} required value={newChNo} onChange={(e) => setNewChNo(Number(e.target.value))} />
              </div>
              <div className="field">
                <label>Tên Chương chuẩn *</label>
                <input
                  type="text"
                  required
                  placeholder="Ví dụ: Chương IV. Một số hình phẳng trong thực tiễn"
                  value={newChTitle}
                  onChange={(e) => setNewChTitle(e.target.value)}
                />
              </div>
              <div className="field">
                <label>Số thứ tự Bài *</label>
                <input type="number" min={1} required value={newLesNo} onChange={(e) => setNewLesNo(Number(e.target.value))} />
              </div>
              <div className="field">
                <label>Tên Bài học chuẩn *</label>
                <input
                  type="text"
                  required
                  placeholder="Ví dụ: Bài 1. Hình tam giác đều. Hình vuông. Hình lục giác đều"
                  value={newLesTitle}
                  onChange={(e) => setNewLesTitle(e.target.value)}
                />
              </div>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
                <button type="button" className="btn btn-secondary" onClick={() => catalogDialogRef.current?.close()}>
                  Đóng
                </button>
                <button type="submit" className="btn btn-primary">
                  Lưu danh mục
                </button>
              </div>
            </form>
          </dialog>
        </div>
      ) : null}

      {/* TAB 2: QUẢN LÝ ĐỢT BÀI, LINK GIAO BÀI & CÂY THƯ MỤC DRIVE */}
      {activeTab === 'batches' ? (
        <div className="card">
          <h2>Danh sách Đợt giao bài &amp; Trạng thái cây thư mục Drive</h2>
          <p className="hint">
            Cây thư mục chuẩn: <code>Studio_BTVN_Pilot / Mon / Khoi_X / Chuong_XX / Bai_YY / Ma_dot / 01..05</code>. Đổi tên hiển thị không sinh folder mới.
          </p>

          {batches.length === 0 ? (
            <div className="alert alert-info">Chưa có đợt bài nào. Thầy hãy tải tài liệu và bấm Duyệt ở Tab 1.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              {batches.map((b) => {
                const studentShareUrl = `${window.location.origin}/?dot=${encodeURIComponent(b.batch_code)}`;
                const pathSegs = (b.drive_tree?.path_segments || []).join(' / ');
                return (
                  <div key={b.batch_code} style={{ border: '1.5px solid var(--border)', borderRadius: '12px', padding: '1rem' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'start', gap: '0.5rem' }}>
                      <div>
                        <strong style={{ fontSize: '1.1rem' }}>{b.display_title}</strong>{' '}
                        <span className="pill pill-blue">{b.batch_code}</span>{' '}
                        <span className={`pill ${b.drive_status === 'SAN_SANG' ? 'pill-green' : 'pill-red'}`}>
                          {b.drive_status === 'SAN_SANG' ? 'Drive sẵn sàng nhận bài' : 'Chưa sẵn sàng nhận bài (Lỗi Drive)'}
                        </span>
                      </div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => {
                            navigator.clipboard?.writeText(studentShareUrl);
                            setBanner({ type: 'info', text: `Đã chép link riêng cho học sinh: ${studentShareUrl}` });
                          }}
                        >
                          <Copy size={16} aria-hidden="true" /> Copy link HS
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => handleRenameBatchDisplayTitle(b.batch_code, b.display_title)}
                        >
                          Đổi tên hiển thị
                        </button>
                        {b.drive_status !== 'SAN_SANG' ? (
                          <button
                            type="button"
                            className="btn btn-danger"
                            onClick={() => handleRetryDrive(b.batch_code)}
                          >
                            <FolderSync size={16} aria-hidden="true" /> Thử lại tạo thư mục Drive
                          </button>
                        ) : null}
                      </div>
                    </div>

                    <div className="hint" style={{ marginTop: '0.4rem' }}>
                      Khối {b.grade} • Lớp <strong>{b.class_name}</strong> • Hạn nộp (Giờ VN): <strong>{formatVnDateTime(b.due_at_iso)}</strong> • {b.chapter_title} → {b.lesson_title}
                    </div>
                    {pathSegs ? (
                      <div className="hint">
                        Đường dẫn Drive: <code>{pathSegs}</code> (đủ 5 thư mục: 01_De_va_Dap_an .. 05_Can_xem_lai)
                      </div>
                    ) : null}
                    {b.drive_error ? (
                      <div className="alert alert-danger" style={{ marginTop: '0.5rem', marginBottom: 0 }}>
                        Chi tiết lỗi Drive: {b.drive_error}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      {/* TAB 3: BẢNG THEO DÕI, CHẤM BÀI, ĐỐI SOÁT NGOÀI & XUẤT EXCEL */}
      {activeTab === 'grading' ? (
        <div>
          {/* 8 chỉ số thống kê */}
          {dashboard?.metrics ? (
            <div className="metrics-grid">
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--accent-blue)' }}>{dashboard.metrics.submitted_count}</div>
                <div className="metric-label">Đã nộp đủ</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--text-muted)' }}>{dashboard.metrics.not_submitted_count}</div>
                <div className="metric-label">Chưa nộp (theo DS lớp)</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--warning)' }}>{dashboard.metrics.late_count}</div>
                <div className="metric-label">Nộp muộn</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--danger)' }}>{dashboard.metrics.missing_pages_count}</div>
                <div className="metric-label">Thiếu / Mờ trang</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--warning)' }}>{dashboard.metrics.pending_identity_count}</div>
                <div className="metric-label">Chờ xác minh danh tính</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--danger)' }}>{dashboard.metrics.needs_review_count}</div>
                <div className="metric-label">Cần xem lại</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--primary)' }}>{dashboard.metrics.draft_graded_count}</div>
                <div className="metric-label">Đã chấm nháp / Đối soát</div>
              </div>
              <div className="metric-card">
                <div className="metric-value" style={{ color: 'var(--success)' }}>{dashboard.metrics.published_count}</div>
                <div className="metric-label">Đã công bố</div>
              </div>
            </div>
          ) : null}

          <div className="card">
            <search>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadDashboard();
                }}
                style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem', alignItems: 'end', marginBottom: '1rem' }}
              >
                <div className="field" style={{ marginBottom: 0, minWidth: '120px' }}>
                  <label>Lọc Khối</label>
                  <select value={filterGrade} onChange={(e) => setFilterGrade(e.target.value)}>
                    <option value="">Tất cả khối</option>
                    {['6', '7', '8', '9', '10', '11', '12'].map((g) => (
                      <option key={g} value={g}>
                        Khối {g}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field" style={{ marginBottom: 0, minWidth: '130px' }}>
                  <label>Lọc Lớp</label>
                  <input type="text" placeholder="Ví dụ: 6A1" value={filterClass} onChange={(e) => setFilterClass(e.target.value)} />
                </div>
                <div className="field" style={{ marginBottom: 0, minWidth: '240px', flex: 1 }}>
                  <label>Lọc Đợt bài</label>
                  <select value={filterBatchCode} onChange={(e) => setFilterBatchCode(e.target.value)}>
                    <option value="">Tất cả đợt bài</option>
                    {batches.map((b) => (
                      <option key={b.batch_code} value={b.batch_code}>
                        {b.batch_code} — {b.display_title}
                      </option>
                    ))}
                  </select>
                </div>
                <button type="submit" className="btn btn-primary">
                  Áp dụng bộ lọc
                </button>
                <a className="btn btn-secondary" href={`/api/teacher/export-excel?${excelQuery.toString()}`}>
                  <Download size={18} aria-hidden="true" /> Xuất Excel (Điểm chưa chốt để trống)
                </a>
                <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
                  <FileSpreadsheet size={18} aria-hidden="true" /> Nhập điểm ngoài (Đối soát 3 khóa)
                  <input type="file" accept=".xlsx,.csv,.json" hidden onChange={handleImportExternalGrades} />
                </label>
                <button type="button" className="btn btn-primary" onClick={handlePublishBatchApproved}>
                  <Send size={18} aria-hidden="true" /> Công bố bài đã duyệt của đợt
                </button>
              </form>
            </search>

            {/* Cảnh báo hàng đợi Cần xem lại (05_Can_xem_lai) */}
            {dashboard?.review_queue?.length > 0 ? (
              <div className="alert alert-warning">
                <strong><AlertCircle size={18} aria-hidden="true" /> Danh sách mục Cần xem lại ({dashboard.review_queue.length}):</strong>
                <ul style={{ margin: '0.35rem 0 0' }}>
                  {dashboard.review_queue.slice(0, 8).map((rq: any) => (
                    <li key={rq.id}>
                      [{rq.batch_code} • {rq.reason_code}] {rq.detail}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div tabIndex={0} role="region" aria-label="Bảng theo dõi bài nộp và chấm bài" className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Đợt</th>
                    <th>Mã HS</th>
                    <th>Họ và tên</th>
                    <th>Lớp</th>
                    <th>Phiên bản</th>
                    <th>Trang</th>
                    <th>Danh tính</th>
                    <th>Trạng thái chấm</th>
                    <th>Điểm</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {(dashboard?.rows || []).map((r: any, idx: number) => {
                    const stInfo = GRADING_STATUS_LABELS[r.grading_status] || { text: r.grading_status, pill: 'pill-slate' };
                    return (
                      <tr key={r.submission_code || `not-sub-${r.batch_code}-${r.student_code}-${idx}`}>
                        <td data-label="Đợt">
                          <code>{r.batch_code}</code>
                        </td>
                        <td data-label="Mã HS">{r.student_code}</td>
                        <td data-label="Họ tên">
                          <strong>{r.full_name}</strong>
                          {r.is_late ? <span className="pill pill-amber" style={{ marginLeft: '0.35rem' }}>Muộn</span> : null}
                        </td>
                        <td data-label="Lớp">{r.class_name}</td>
                        <td data-label="Phiên bản">{r.version_no ? `Lần ${r.version_no}` : '—'}</td>
                        <td data-label="Trang">
                          {r.row_type === 'SUBMITTED' ? `${r.uploaded_pages_count}/${r.expected_pages}` : '—'}
                        </td>
                        <td data-label="Danh tính">
                          <span className={`pill ${r.identity_status === 'DA_XAC_MINH' ? 'pill-green' : 'pill-amber'}`}>
                            {r.identity_status === 'DA_XAC_MINH' ? 'Đã xác minh' : 'Chờ xác minh'}
                          </span>
                        </td>
                        <td data-label="Trạng thái">
                          <span className={`pill ${stInfo.pill}`}>{stInfo.text}</span>
                          {r.reason ? <div className="hint">{r.reason}</div> : null}
                        </td>
                        <td data-label="Điểm">
                          {r.total_score !== null && r.total_score !== undefined ? (
                            <strong>{r.total_score}</strong>
                          ) : (
                            <span className="hint">(Trống)</span>
                          )}
                        </td>
                        <td data-label="Thao tác">
                          {r.submission_code ? (
                            <button
                              type="button"
                              className="btn btn-primary"
                              style={{ minBlockSize: '38px', padding: '0.35rem 0.75rem' }}
                              onClick={() => setActiveSubmissionToGrade(r.submission_code)}
                            >
                              Mở chấm &amp; Xem ảnh
                            </button>
                          ) : (
                            <span className="hint">Chưa nộp</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}

      {/* TAB 4: DANH SÁCH LỚP & CẤU HÌNH KẾT NỐI DRIVE + TÍN HIỆU CHẤM TỨC THÌ */}
      {activeTab === 'roster_drive' ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1rem' }}>
          <div className="card">
            <h2><Users size={20} aria-hidden="true" /> Quản lý Danh sách lớp (Excel / CSV)</h2>
            <p className="hint">
              Cột hỗ trợ: <code>student_code, full_name, grade, class_name, login_code, pin</code>. Hai học sinh trùng họ tên được tách riêng hoàn toàn theo <code>student_code</code>.
            </p>
            <label className="btn btn-primary" style={{ cursor: 'pointer', marginBottom: '1rem' }}>
              <Upload size={18} aria-hidden="true" /> Tải lên danh sách lớp (.xlsx / .csv)
              <input type="file" accept=".xlsx,.csv" hidden onChange={handleImportRoster} />
            </label>

            <div tabIndex={0} role="region" aria-label="Danh sách học sinh" className="table-wrapper" style={{ maxBlockSize: '360px' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Mã HS</th>
                    <th>Họ và tên</th>
                    <th>Lớp</th>
                    <th>Tài khoản đăng nhập</th>
                  </tr>
                </thead>
                <tbody>
                  {students.map((st) => (
                    <tr key={st.id}>
                      <td data-label="Mã HS"><code>{st.student_code}</code></td>
                      <td data-label="Họ tên">{st.full_name}</td>
                      <td data-label="Lớp">{st.class_name} (K{st.grade})</td>
                      <td data-label="Đăng nhập"><code>{st.login_code}</code></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="card">
            <h2><Settings size={20} aria-hidden="true" /> Kết nối Google Drive &amp; Chấm tức thì khi có bài</h2>
            {sysConfig ? (
              <>
                <div className={`alert ${sysConfig.drive_health?.ok ? 'alert-success' : 'alert-danger'}`}>
                  <div><strong>Chế độ Drive hiện hành:</strong> <code>{sysConfig.drive_health?.mode}</code></div>
                  <div>
                    <strong>Thư mục Google Drive đích:</strong>{' '}
                    <code>{sysConfig.config?.google_drive_root_folder_id}</code> (Nhánh thử: <code>Studio_BTVN_Pilot</code>)
                  </div>
                  <div>
                    <strong>Tài khoản Gemini phụ trách chấm trên Drive:</strong>{' '}
                    <code>{sysConfig.config?.gemini_grader_account_hint}</code>
                  </div>
                  {sysConfig.drive_health?.note ? <div className="hint" style={{ marginTop: '0.35rem' }}>{sysConfig.drive_health.note}</div> : null}
                  {sysConfig.drive_health?.error ? <div>Lỗi: {sysConfig.drive_health.error}</div> : null}
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={Boolean(sysConfig.config?.instant_trigger_on_submit)}
                    onChange={(e) => handleUpdateRuntimeConfig({ instant_trigger_on_submit: e.target.checked })}
                  />
                  <span>
                    <strong>Phát tín hiệu chấm tức thì ngay khi có bài nộp đủ</strong> (ghi cờ <code>_READY_TO_GRADE_*.json</code> lên Drive &amp; gọi Webhook liền để chấm ngay mà không phải đợi tới 17h00, không can thiệp lịch 17h00 hiện có)
                  </span>
                </label>

                <div className="field" style={{ marginTop: '0.5rem' }}>
                  <label>URL Webhook kích hoạt bộ chấm ngay khi học sinh nộp bài (Google Apps Script / Local Watcher)</label>
                  <div style={{ display: 'flex', gap: '0.5rem' }}>
                    <input
                      type="url"
                      placeholder="https://script.google.com/macros/s/.../exec"
                      defaultValue={sysConfig.config?.instant_webhook_url || ''}
                      onBlur={(e) => handleUpdateRuntimeConfig({ instant_webhook_url: e.target.value })}
                    />
                  </div>
                </div>

                <hr style={{ border: 0, borderTop: '1px solid var(--border)', margin: '0.85rem 0' }} />

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={Boolean(sysConfig.simulate_drive_failure)}
                    onChange={(e) => handleUpdateRuntimeConfig({ simulate_drive_failure: e.target.checked })}
                  />
                  <span>
                    <strong>[Kiểm thử Ca 5] Giả lập lỗi mất kết nối Google Drive</strong> (để kiểm tra hệ thống không báo thành công giả và thử lại không sinh folder trùng)
                  </span>
                </label>

                <div className="hint" style={{ marginTop: '0.5rem' }}>
                  Worker AI trực tiếp trên máy chủ: <strong>{sysConfig.config?.instant_ai_grading_enabled ? 'Đang bật (chế độ nháp)' : 'Đang TẮT mặc định (0 tốn token theo Mục 5 Đặc tả)'}</strong> • Token dùng hôm nay: {sysConfig.tokens_used_today} / {sysConfig.config?.ai_daily_token_budget}
                </div>
              </>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
};
