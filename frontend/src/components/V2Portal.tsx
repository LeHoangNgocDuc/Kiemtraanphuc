import React, { useEffect, useState } from 'react';
import { apiFetch } from '../api';

interface ClassDetail {
  class_id: string;
  has_roster: boolean;
  allow_self_register: boolean;
}

interface GradeItem {
  grade: string;
  label: string;
  classes: string[];
  class_details: ClassDetail[];
}

const DEFAULT_GRADES = ['6', '7', '8', '9', '10', '11', '12'];
const GRADE_EMOJI: Record<string, string> = {
  '6': '📘', '7': '📗', '8': '📙', '9': '📕', '10': '📘', '11': '📗', '12': '📙',
};

const STATUS_STYLE: Record<string, { bg: string; fg: string }> = {
  NEW: { bg: '#dbeafe', fg: '#1d4ed8' },
  CHUA_NOP: { bg: '#fee2e2', fg: '#b91c1c' },
  DA_NOP: { bg: '#ccfbf1', fg: '#0f766e' },
  DANG_CHAM: { bg: '#fef3c7', fg: '#b45309' },
  DA_TRA_BAI: { bg: '#dcfce7', fg: '#15803d' },
  DANG_CHAM_LAI: { bg: '#f3e8ff', fg: '#6d28d9' },
  CLOSED: { bg: '#e2e8f0', fg: '#475569' },
  UPCOMING: { bg: '#e2e8f0', fg: '#475569' },
};

// Ghép nhiều ảnh JPEG thành 1 tệp PDF chuẩn ngay trên trình duyệt (0 thư viện ngoài, 0 tải server)
function buildPdfBase64(pages: { dataUrl: string; width: number; height: number }[]): string {
  const enc = new TextEncoder();
  const chunks: Uint8Array[] = [];
  const offsets: number[] = [0];
  let len = 0;
  const push = (b: Uint8Array) => { chunks.push(b); len += b.length; };
  push(enc.encode('%PDF-1.4\n'));
  const objs: Array<string | { h: string; b: Uint8Array; f: string }> = ['', ''];
  const pids: number[] = [];
  pages.forEach((p) => {
    const bin = atob(p.dataUrl.split(',')[1]);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    const w = 595;
    const h = Math.round((595 * p.height) / p.width);
    const imgN = objs.length + 1;
    objs.push({
      h: `${imgN} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${p.width} /Height ${p.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${arr.length} >>\nstream\n`,
      b: arr,
      f: `\nendstream\nendobj\n`,
    });
    const cs = `q ${w} 0 0 ${h} 0 0 cm /Im0 Do Q\n`;
    const cN = objs.length + 1;
    objs.push(`${cN} 0 obj\n<< /Length ${cs.length} >>\nstream\n${cs}endstream\nendobj\n`);
    const pN = objs.length + 1;
    pids.push(pN);
    objs.push(`${pN} 0 obj\n<< /Type /Page /Parent 2 0 R /Resources << /XObject << /Im0 ${imgN} 0 R >> >> /MediaBox [0 0 ${w} ${h}] /Contents ${cN} 0 R >>\nendobj\n`);
  });
  objs[0] = `1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n`;
  objs[1] = `2 0 obj\n<< /Type /Pages /Kids [${pids.map((i) => `${i} 0 R`).join(' ')}] /Count ${pages.length} >>\nendobj\n`;
  objs.forEach((o) => {
    offsets.push(len);
    if (typeof o === 'string') push(enc.encode(o));
    else { push(enc.encode(o.h)); push(o.b); push(enc.encode(o.f)); }
  });
  const xr = len;
  push(
    enc.encode(
      `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` +
        offsets.slice(1).map((x) => `${String(x).padStart(10, '0')} 00000 n \n`).join('') +
        `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xr}\n%%EOF`
    )
  );
  const all = new Uint8Array(len);
  let pos = 0;
  chunks.forEach((c) => { all.set(c, pos); pos += c.length; });
  let s = '';
  for (let i = 0; i < all.length; i += 8192) {
    s += String.fromCharCode(...Array.from(all.subarray(i, i + 8192)));
  }
  return btoa(s);
}

export const V2Portal: React.FC<{ initialArea?: 'student' | 'teacher'; onOpenLegacy?: () => void }> = ({
  initialArea = 'student',
  onOpenLegacy,
}) => {
  const [area, setArea] = useState<'student' | 'teacher'>(initialArea);
  const [grades, setGrades] = useState<GradeItem[]>([]);
  const [catalogMeta, setCatalogMeta] = useState<{ total: number; lastSync: string; sheetId: string; src: string; err: string }>({
    total: 0, lastSync: '', sheetId: '1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk', src: '', err: '',
  });
  const [toast, setToast] = useState<{ msg: string; err?: boolean } | null>(null);

  // Student flow
  const [stuStep, setStuStep] = useState<'grade' | 'class' | 'login' | 'home'>('grade');
  const [selectedGrade, setSelectedGrade] = useState<GradeItem | null>(null);
  const [selectedClass, setSelectedClass] = useState<ClassDetail | null>(null);
  const [manualClassInput, setManualClassInput] = useState('');
  const [loginMode, setLoginMode] = useState<'official' | 'temp' | 'recover'>('official');
  const [fullName, setFullName] = useState('');
  const [nameSuggestions, setNameSuggestions] = useState<string[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [pin, setPin] = useState('');
  const pinInputRef = React.useRef<HTMLInputElement | null>(null);
  const [recoverCode, setRecoverCode] = useState('');
  const [remember, setRemember] = useState(true);
  const [stuToken, setStuToken] = useState<string>(() => localStorage.getItem('ap_v2_stu_tok') || '');
  const [home, setHome] = useState<any | null>(null);
  const [stuTab, setStuTab] = useState<'home' | 'exams' | 'submit' | 'results'>('home');
  const [activeBatch, setActiveBatch] = useState<any | null>(null);
  const [scanPages, setScanPages] = useState<{ id: string; dataUrl: string; width: number; height: number }[]>([]);
  const [uploading, setUploading] = useState(false);
  const [recoveryAlert, setRecoveryAlert] = useState('');
  const [reviewTarget, setReviewTarget] = useState<string>('');
  const [rvForm, setRvForm] = useState({ question: '', page: '', content: '', reason: '' });

  // Teacher flow
  const [tchToken, setTchToken] = useState<string>(() => localStorage.getItem('ap_v2_tch_tok') || '');
  const [tchPass, setTchPass] = useState('');
  const [tchDash, setTchDash] = useState<any | null>(null);
  const [syncError, setSyncError] = useState('');
  const [syncing, setSyncing] = useState(false);
  const [previewClass, setPreviewClass] = useState('');
  const [previewData, setPreviewData] = useState<any | null>(null);
  const [aiModal, setAiModal] = useState<{ submission_id: string; batch_id: string; version_no: number; review_round: number } | null>(null);
  const [aiForm, setAiForm] = useState({ source: 'GEMINI', score: '', max_score: '10', result_file_id: '', status: 'FINAL' });
  const [newStu, setNewStu] = useState({ class_id: '', display_name: '', phone_or_pin: '', note: '' });
  const [stuClassFilter, setStuClassFilter] = useState('');
  const [rosterMsg, setRosterMsg] = useState<{ text: string; err?: boolean } | null>(null);
  const [customSyncUrl, setCustomSyncUrl] = useState('');

  const notify = (msg: string, err = false) => {
    setToast({ msg, err });
    setTimeout(() => setToast(null), 4000);
  };

  async function loadGrades() {
    try {
      const r = await apiFetch('/api/v2/catalog/grades');
      setGrades(r.grades || []);
      setCatalogMeta({
        total: r.total_folders_indexed || 0,
        lastSync: r.last_sync_at || '',
        sheetId: r.catalog_spreadsheet_id || '',
        src: r.last_source || '',
        err: r.last_sync_error || '',
      });
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function loadHome(tok = stuToken) {
    if (!tok) return;
    try {
      const r = await apiFetch('/api/v2/student/home', { headers: { Authorization: `Bearer ${tok}` } });
      setHome(r);
      setStuStep('home');
    } catch {
      localStorage.removeItem('ap_v2_stu_tok');
      setStuToken('');
    }
  }

  async function loadTeacherDash(tok = tchToken) {
    if (!tok) return;
    try {
      const r = await apiFetch('/api/v2/teacher/dashboard', { headers: { Authorization: `Bearer ${tok}` } });
      setTchDash(r);
      if (r.stats?.last_sync_error) setSyncError(r.stats.last_sync_error);
      else setSyncError('');
    } catch {
      localStorage.removeItem('ap_v2_tch_tok');
      setTchToken('');
    }
  }

  useEffect(() => {
    loadGrades();
    if (stuToken) loadHome(stuToken);
    if (tchToken) loadTeacherDash(tchToken);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Gợi ý tên học sinh có dấu chính xác khi gõ có dấu hoặc không dấu (chỉ tối đa 8 tên, không lộ SĐT/PIN)
  useEffect(() => {
    if (stuStep !== 'login' || loginMode !== 'official' || !selectedClass?.class_id) {
      setNameSuggestions([]);
      return;
    }
    const q = fullName.trim();
    if (q.length < 2) {
      setNameSuggestions([]);
      return;
    }
    const t = setTimeout(async () => {
      try {
        const r = await apiFetch(
          `/api/v2/student/suggest-names?class_id=${encodeURIComponent(selectedClass.class_id)}&q=${encodeURIComponent(q)}`
        );
        setNameSuggestions(r.names || []);
      } catch {
        setNameSuggestions([]);
      }
    }, 180);
    return () => clearTimeout(t);
  }, [fullName, stuStep, loginMode, selectedClass]);

  function openClassForLogin(cls: ClassDetail) {
    setSelectedClass(cls);
    setLoginMode(!cls.has_roster && cls.allow_self_register ? 'temp' : 'official');
    setStuStep('login');
  }

  function pickGrade(g: GradeItem) {
    setSelectedGrade(g);
    setManualClassInput(`${g.grade}A`);
    const list = g.class_details?.length
      ? g.class_details
      : g.classes.map((c) => ({ class_id: c, has_roster: false, allow_self_register: true }));
    if (list.length === 1) {
      openClassForLogin(list[0]);
    } else {
      setStuStep('class');
    }
  }

  async function handleStudentLogin() {
    if (!selectedClass) return;
    try {
      const r = await apiFetch('/api/v2/student/login', {
        method: 'POST',
        body: JSON.stringify({ class_id: selectedClass.class_id, full_name: fullName, pin, remember_device: remember }),
      });
      setStuToken(r.token);
      localStorage.setItem('ap_v2_stu_tok', r.token);
      await loadHome(r.token);
      notify('Đăng nhập thành công!');
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleTempRegister() {
    if (!selectedClass) return;
    try {
      const r = await apiFetch('/api/v2/student/register-temp', {
        method: 'POST',
        body: JSON.stringify({ class_id: selectedClass.class_id, full_name: fullName }),
      });
      setStuToken(r.token);
      localStorage.setItem('ap_v2_stu_tok', r.token);
      setRecoveryAlert(`Mã khôi phục riêng của em: ${r.recovery_code} (lưu lại để xem bài khi đổi máy).`);
      await loadHome(r.token);
      notify('Đã tạo hồ sơ học sinh thành công!');
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleRecover() {
    try {
      const r = await apiFetch('/api/v2/student/recover', {
        method: 'POST',
        body: JSON.stringify({ recovery_code: recoverCode }),
      });
      setStuToken(r.token);
      localStorage.setItem('ap_v2_stu_tok', r.token);
      await loadHome(r.token);
      notify('Đã khôi phục hồ sơ thành công!');
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleStudentLogout() {
    try { await apiFetch('/api/v2/student/logout', { method: 'POST', headers: { Authorization: `Bearer ${stuToken}` } }); } catch { /* ignore */ }
    localStorage.removeItem('ap_v2_stu_tok');
    setStuToken('');
    setHome(null);
    setStuStep('grade');
  }

  function addFiles(files: FileList | null) {
    if (!files) return;
    Array.from(files).forEach((f) => {
      const rd = new FileReader();
      rd.onload = (ev) => {
        const img = new Image();
        img.onload = () => {
          const sc = Math.min(1, 1400 / Math.max(img.width, img.height));
          const c = document.createElement('canvas');
          c.width = Math.round(img.width * sc);
          c.height = Math.round(img.height * sc);
          c.getContext('2d')?.drawImage(img, 0, 0, c.width, c.height);
          setScanPages((prev) => [...prev, { id: Math.random().toString(36).slice(2, 9), dataUrl: c.toDataURL('image/jpeg', 0.78), width: c.width, height: c.height }]);
        };
        img.src = String(ev.target?.result || '');
      };
      rd.readAsDataURL(f);
    });
  }

  function rotateScan(idx: number) {
    const p = scanPages[idx];
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas');
      c.width = img.height;
      c.height = img.width;
      const ctx = c.getContext('2d');
      if (!ctx) return;
      ctx.translate(c.width / 2, c.height / 2);
      ctx.rotate(Math.PI / 2);
      ctx.drawImage(img, -img.width / 2, -img.height / 2);
      setScanPages((prev) => prev.map((it, i) => (i === idx ? { ...it, dataUrl: c.toDataURL('image/jpeg', 0.8), width: c.width, height: c.height } : it)));
    };
    img.src = p.dataUrl;
  }

  function enhanceScan(idx: number) {
    const p = scanPages[idx];
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas');
      c.width = img.width;
      c.height = img.height;
      const ctx = c.getContext('2d');
      if (!ctx) return;
      ctx.drawImage(img, 0, 0);
      const id = ctx.getImageData(0, 0, c.width, c.height);
      const d = id.data;
      for (let i = 0; i < d.length; i += 4) {
        for (let k = 0; k < 3; k++) d[i + k] = Math.min(255, Math.max(0, 1.2 * (d[i + k] - 128) + 140));
      }
      ctx.putImageData(id, 0, 0);
      setScanPages((prev) => prev.map((it, i) => (i === idx ? { ...it, dataUrl: c.toDataURL('image/jpeg', 0.8) } : it)));
    };
    img.src = p.dataUrl;
  }

  async function handleSubmitPdf() {
    if (!activeBatch || !scanPages.length || uploading) return;
    setUploading(true);
    try {
      const mergedPdf = buildPdfBase64(scanPages);
      const r = await apiFetch('/api/v2/student/finalize-submission', {
        method: 'POST',
        headers: { Authorization: `Bearer ${stuToken}` },
        body: JSON.stringify({
          batch_id: activeBatch.batch_id,
          client_session_id: `CS_${activeBatch.batch_id}_${scanPages.map((p) => p.id).join('')}`,
          page_count: scanPages.length,
          merged_pdf_base64: mergedPdf,
        }),
      });
      notify(`Đã nộp thành công! Biên nhận: ${r.submission.receipt}`);
      setScanPages([]);
      await loadHome();
    } catch (e: any) {
      notify(e.message, true);
    } finally {
      setUploading(false);
    }
  }

  async function handleSubmitRegrade() {
    if (!reviewTarget || !rvForm.reason.trim()) return notify('Vui lòng nhập lý do.', true);
    try {
      await apiFetch('/api/v2/student/regrade-request', {
        method: 'POST',
        headers: { Authorization: `Bearer ${stuToken}` },
        body: JSON.stringify({ publication_id: reviewTarget, ...rvForm }),
      });
      setReviewTarget('');
      setRvForm({ question: '', page: '', content: '', reason: '' });
      notify('Đã gửi yêu cầu chấm lại!');
      await loadHome();
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleTeacherLogin() {
    try {
      const r = await apiFetch('/api/v2/teacher/login', { method: 'POST', body: JSON.stringify({ password: tchPass }) });
      setTchToken(r.token);
      localStorage.setItem('ap_v2_tch_tok', r.token);
      await loadTeacherDash(r.token);
      notify('Đăng nhập giáo viên thành công!');
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleTeacherLogout() {
    try { await apiFetch('/api/v2/teacher/logout', { method: 'POST', headers: { Authorization: `Bearer ${tchToken}` } }); } catch { /* ignore */ }
    localStorage.removeItem('ap_v2_tch_tok');
    setTchToken('');
    setTchDash(null);
  }

  async function handleSyncCatalog() {
    setSyncing(true);
    setSyncError('');
    try {
      const r = await apiFetch('/api/v2/teacher/sync-catalog', { method: 'POST', headers: { Authorization: `Bearer ${tchToken}` } });
      notify(`Đã đồng bộ ${r.exams_count} đợt kiểm tra (${r.source})!`);
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
      setSyncError(e.message);
      notify('Không tải được cây thư mục tự động — xem hướng dẫn bên dưới.', true);
    } finally {
      setSyncing(false);
    }
  }

  async function handleCheckExamFiles() {
    try {
      const r = await apiFetch('/api/v2/teacher/check-exam-files', { method: 'POST', headers: { Authorization: `Bearer ${tchToken}` } });
      notify(r.ok ? `Đã kiểm tra ${r.checked_folders} thư mục, cập nhật ${r.updated_exams} đề mới.` : (r.detail || 'Chưa cấu hình Drive credentials.'), !r.ok);
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleUploadCatalogCsv(file: File | undefined) {
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    try {
      const r = await apiFetch('/api/v2/teacher/import-catalog-csv', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: fd,
      });
      setSyncError('');
      notify(`Đã nhập danh mục (${r.exams_count} đợt, ẩn ${r.hidden_rows_filtered} thư mục nội bộ).`);
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
      setSyncError(e.message);
      notify(e.message, true);
    }
  }

  async function handleUploadRosterCsv(file: File | undefined) {
    if (!file) return;
    setRosterMsg({ text: `Đang đọc tệp ${file.name}...` });
    const fd = new FormData();
    fd.append('file', file);
    try {
      const r = await apiFetch('/api/v2/teacher/import-roster', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: fd,
      });
      const msg = `Đã nạp thêm ${r.inserted} học sinh (bỏ qua ${r.skipped_duplicate || 0} trùng, ${r.needs_review} cần kiểm tra SĐT/PIN).`;
      setRosterMsg({ text: msg });
      notify(msg);
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
      setRosterMsg({ text: `Lỗi nạp tệp: ${e.message}`, err: true });
      notify(e.message, true);
    }
  }

  async function handleSaveCustomSyncUrl() {
    const val = customSyncUrl.trim();
    if (!val) return notify('Vui lòng dán đường dẫn GAS /exec hoặc liên kết CSV.', true);
    setSyncing(true);
    setSyncError('');
    const body = val.includes('script.google.com')
      ? { gas_backend_url: val }
      : { catalog_csv_url: val };
    try {
      const r = await apiFetch('/api/v2/teacher/sync-config', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: JSON.stringify(body),
      });
      notify(`Đã đồng bộ ${r.exams_count} đợt kiểm tra (${r.source})!`);
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
      setSyncError(e.message);
      notify(e.message, true);
    } finally {
      setSyncing(false);
    }
  }

  async function handleAddSingleStudent() {
    if (!newStu.class_id.trim() || !newStu.display_name.trim()) {
      return notify('Vui lòng nhập đầy đủ lớp và họ tên học sinh.', true);
    }
    try {
      const r = await apiFetch('/api/v2/teacher/students', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: JSON.stringify(newStu),
      });
      setRosterMsg({ text: r.message || 'Đã thêm học sinh!' });
      notify(r.message || 'Đã thêm học sinh!');
      setNewStu({ ...newStu, display_name: '', phone_or_pin: '', note: '' });
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
      setRosterMsg({ text: `Không thêm được: ${e.message}`, err: true });
      notify(e.message, true);
    }
  }

  async function handleToggleBatch(batchId: string, state: string) {
    try {
      await apiFetch(`/api/v2/teacher/batches/${batchId}`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: JSON.stringify({ state }),
      });
      await loadTeacherDash();
      notify(`Đã chuyển trạng thái đợt sang ${state}.`);
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handlePreviewStudent(classId: string) {
    try {
      const r = await apiFetch(`/api/v2/teacher/preview-student/${encodeURIComponent(classId)}`, {
        headers: { Authorization: `Bearer ${tchToken}` },
      });
      setPreviewClass(classId);
      setPreviewData(r);
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handleSaveAiResult() {
    if (!aiModal) return;
    try {
      await apiFetch('/api/v2/teacher/ai-result', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: JSON.stringify({ ...aiModal, ...aiForm, max_score: Number(aiForm.max_score) || 10 }),
      });
      setAiModal(null);
      notify('Đã lưu kết quả & chạy đối chiếu 2 nguồn!');
      await loadTeacherDash();
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  async function handlePublishAlert(a: any) {
    const score = prompt('Nhập điểm chính thức giáo viên duyệt công bố:');
    if (score === null || !score.trim()) return;
    try {
      await apiFetch('/api/v2/teacher/publish-decision', {
        method: 'POST',
        headers: { Authorization: `Bearer ${tchToken}` },
        body: JSON.stringify({
          submission_id: a.submission_id,
          version_no: a.version_no || 1,
          review_round: a.review_round || 0,
          score,
          max_score: 10,
          chosen_source: 'TEACHER',
          resolution_note: 'Giáo viên duyệt thủ công',
        }),
      });
      notify('Đã công bố kết quả chính thức!');
      await loadTeacherDash();
    } catch (e: any) {
      notify(e.message, true);
    }
  }

  const cardStyle: React.CSSProperties = {
    background: '#fff', border: '1px solid #d4e0f0', borderRadius: 16, padding: 16, marginBottom: 14,
    boxShadow: '0 6px 20px rgba(19,86,168,0.08)',
  };

  const displayGrades: GradeItem[] = grades.length > 0
    ? grades
    : DEFAULT_GRADES.map((g) => ({ grade: g, label: `Khối ${g}`, classes: [], class_details: [] }));

  return (
    <div style={{ minHeight: '100vh', background: '#f3f7fd', color: '#12233d', paddingBottom: 88, fontSize: 16 }}>
      {/* Topbar */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '10px 14px', background: '#fff', borderBottom: '1px solid #d4e0f0', flexWrap: 'wrap' }}>
        <span style={{ fontSize: 12.5, fontWeight: 700, padding: '4px 10px', borderRadius: 999, background: catalogMeta.total > 0 ? '#dcfce7' : '#e0f2fe', color: catalogMeta.total > 0 ? '#15803d' : '#0369a1' }}>
          AN PHÚC V2.0 · CAY_THU_MUC ({catalogMeta.total} thư mục)
        </span>
        <div style={{ display: 'flex', gap: 8 }}>
          {onOpenLegacy && (
            <button type="button" onClick={onOpenLegacy} style={{ minHeight: 38, padding: '6px 10px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', fontSize: 13, cursor: 'pointer' }}>
              Bản V1 Pilot
            </button>
          )}
          <button
            type="button"
            onClick={() => setArea(area === 'student' ? 'teacher' : 'student')}
            style={{ minHeight: 38, padding: '6px 12px', borderRadius: 10, border: '1px solid #1356a8', background: '#fff', color: '#1356a8', fontWeight: 700, cursor: 'pointer' }}
          >
            {area === 'student' ? 'Khu vực Giáo viên' : 'Khu vực Học sinh'}
          </button>
        </div>
      </div>

      {/* Hero */}
      <div style={{ background: 'linear-gradient(135deg,#0f4c9a,#1d70c7)', color: '#fff', textAlign: 'center', padding: '20px 14px', borderRadius: '0 0 22px 22px' }}>
        <h1 style={{ margin: 0, fontSize: 20, fontWeight: 800 }}>TRUNG TÂM TOÁN AN PHÚC</h1>
        <div style={{ fontSize: 14, opacity: 0.92, margin: '4px 0 8px' }}>Vững kiến thức. Chắc tương lai.</div>
        <span style={{ display: 'inline-block', background: 'rgba(255,255,255,0.2)', padding: '4px 14px', borderRadius: 999, fontSize: 13, fontWeight: 700 }}>
          CỔNG NỘP BÀI KIỂM TRA
        </span>
      </div>

      <div style={{ maxWidth: 960, margin: '14px auto', padding: '0 14px' }}>
        {/* ======================== STUDENT ======================== */}
        {area === 'student' && (
          <>
            {stuStep === 'grade' && (
              <div style={cardStyle}>
                <h2 style={{ margin: '0 0 6px', fontSize: 20 }}>Em đang học khối mấy?</h2>
                <div style={{ color: '#516582', fontSize: 14, marginBottom: 12 }}>
                  Danh sách khối và lớp cập nhật tự động từ <code>CAY_THU_MUC</code>.
                </div>
                {grades.length === 0 && (
                  <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', padding: 12, borderRadius: 12, fontSize: 14, marginBottom: 12 }}>
                    Cây thư mục chưa đồng bộ tự động. Em vẫn có thể <strong>chọn khối bên dưới</strong> và nhập tên lớp (ví dụ: <code>6B</code>) để vào cổng học sinh.
                  </div>
                )}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(135px, 1fr))', gap: 12 }}>
                  {displayGrades.map((g) => (
                    <button
                      key={g.grade}
                      type="button"
                      onClick={() => pickGrade(g)}
                      style={{ minHeight: 84, borderRadius: 16, border: '2px solid #d4e0f0', background: '#fff', fontWeight: 800, fontSize: 17, cursor: 'pointer', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 4 }}
                    >
                      <span style={{ fontSize: 26 }}>{GRADE_EMOJI[g.grade] || '📘'}</span>
                      <span>{g.label}</span>
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={() => { setSelectedClass({ class_id: '', has_roster: false, allow_self_register: true }); setLoginMode('recover'); setStuStep('login'); }}
                  style={{ width: '100%', minHeight: 46, marginTop: 14, borderRadius: 12, border: '1px solid #d4e0f0', background: '#f8fafc', fontWeight: 600, cursor: 'pointer' }}
                >
                  Khôi phục hồ sơ tạm bằng mã riêng (KP-…)
                </button>
              </div>
            )}

            {stuStep === 'class' && selectedGrade && (
              <div style={cardStyle}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <h2 style={{ margin: 0, fontSize: 19 }}>Chọn lớp — {selectedGrade.label}</h2>
                  <button type="button" onClick={() => setStuStep('grade')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>← Chọn lại khối</button>
                </div>
                {(selectedGrade.class_details || []).length > 0 ? (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 14 }}>
                    {selectedGrade.class_details.map((c) => (
                      <button
                        key={c.class_id}
                        type="button"
                        onClick={() => openClassForLogin(c)}
                        style={{ minHeight: 76, borderRadius: 16, border: '2px solid #d4e0f0', background: '#fff', fontWeight: 800, fontSize: 17, cursor: 'pointer' }}
                      >
                        🏫 Lớp {c.class_id}
                      </button>
                    ))}
                  </div>
                ) : (
                  <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', padding: 12, borderRadius: 12, marginBottom: 12, fontSize: 14 }}>
                    Chưa có danh sách lớp tự động cho {selectedGrade.label}. Em nhập tên lớp của mình bên dưới để tiếp tục.
                  </div>
                )}
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <input
                    value={manualClassInput}
                    onChange={(e) => setManualClassInput(e.target.value)}
                    placeholder={`VD: ${selectedGrade.grade}A, ${selectedGrade.grade}B`}
                    style={{ flex: 1, minWidth: 160, minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', fontSize: 16 }}
                  />
                  <button
                    type="button"
                    onClick={() => {
                      const cid = manualClassInput.trim().toUpperCase().replace(/^LỚP\s*/i, '');
                      if (!cid) return notify('Vui lòng nhập tên lớp.', true);
                      openClassForLogin({ class_id: cid, has_roster: false, allow_self_register: true });
                    }}
                    style={{ minHeight: 48, padding: '0 18px', borderRadius: 12, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}
                  >
                    Tiếp tục
                  </button>
                </div>
              </div>
            )}

            {stuStep === 'login' && selectedClass && (
              <div style={cardStyle}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 8 }}>
                  <h2 style={{ margin: 0, fontSize: 19 }}>
                    {selectedClass.class_id ? `Lớp ${selectedClass.class_id} – Năm học 2026–2027` : 'Khôi phục hồ sơ tạm'}
                  </h2>
                  <button type="button" onClick={() => setStuStep(selectedGrade ? 'class' : 'grade')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Chọn lại lớp</button>
                </div>

                <div style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
                  {selectedClass.class_id && (
                    <>
                      <button type="button" onClick={() => setLoginMode('official')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: loginMode === 'official' ? '#1356a8' : '#fff', color: loginMode === 'official' ? '#fff' : '#12233d', fontWeight: 700, cursor: 'pointer' }}>
                        Có danh sách lớp
                      </button>
                      {(!selectedClass.has_roster && selectedClass.allow_self_register) && (
                        <button type="button" onClick={() => setLoginMode('temp')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: loginMode === 'temp' ? '#0f766e' : '#fff', color: loginMode === 'temp' ? '#fff' : '#12233d', fontWeight: 700, cursor: 'pointer' }}>
                          Chưa có danh sách
                        </button>
                      )}
                    </>
                  )}
                  <button type="button" onClick={() => setLoginMode('recover')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: loginMode === 'recover' ? '#475569' : '#fff', color: loginMode === 'recover' ? '#fff' : '#12233d', fontWeight: 700, cursor: 'pointer' }}>
                    Mã khôi phục
                  </button>
                </div>

                {loginMode === 'official' && (
                  <>
                    <div style={{ position: 'relative', marginBottom: 12 }}>
                      <input
                        value={fullName}
                        onFocus={() => setShowSuggestions(true)}
                        onBlur={() => setTimeout(() => setShowSuggestions(false), 180)}
                        onChange={(e) => { setFullName(e.target.value); setShowSuggestions(true); }}
                        placeholder="Gõ tên có dấu hoặc không dấu (VD: nguyen van an)"
                        autoComplete="off"
                        style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', fontSize: 16 }}
                      />
                      {showSuggestions && nameSuggestions.length > 0 && (
                        <div style={{ position: 'absolute', left: 0, right: 0, top: 52, background: '#fff', border: '1.5px solid #1356a8', borderRadius: 12, boxShadow: '0 10px 24px rgba(19,86,168,0.16)', zIndex: 25, maxHeight: 260, overflowY: 'auto' }}>
                          {nameSuggestions.map((n) => (
                            <button
                              key={n}
                              type="button"
                              onMouseDown={(e) => {
                                e.preventDefault();
                                setFullName(n);
                                setShowSuggestions(false);
                                setNameSuggestions([]);
                                setTimeout(() => pinInputRef.current?.focus(), 40);
                              }}
                              style={{ display: 'block', width: '100%', textAlign: 'left', padding: '11px 14px', border: 0, borderBottom: '1px solid #eef4fc', background: '#fff', fontSize: 16, fontWeight: 600, color: '#12233d', cursor: 'pointer' }}
                            >
                              {n}
                            </button>
                          ))}
                        </div>
                      )}
                      {fullName.trim().length >= 2 && nameSuggestions.length === 0 && showSuggestions && (
                        <div style={{ fontSize: 12.5, color: '#64748b', marginTop: 4 }}>
                          Chưa thấy gợi ý khớp trong lớp {selectedClass.class_id} — em vẫn có thể nhập đầy đủ họ tên rồi bấm Vào lớp.
                        </div>
                      )}
                    </div>
                    <input ref={pinInputRef} type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="4 số cuối SĐT phụ huynh (giữ số 0 đầu)" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14, fontSize: 15 }}>
                      <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} style={{ width: 20, height: 20 }} />
                      Ghi nhớ đăng nhập trên thiết bị cá nhân
                    </label>
                    <button type="button" onClick={handleStudentLogin} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Vào lớp</button>
                  </>
                )}

                {loginMode === 'temp' && (
                  <>
                    <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', padding: 12, borderRadius: 12, marginBottom: 12, fontSize: 14 }}>
                      Lớp của em chưa có danh sách đăng ký. Em vui lòng nhập đầy đủ họ và tên để tạo hồ sơ tạm và nhận mã khôi phục riêng.
                    </div>
                    <input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Họ và tên đầy đủ" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <button type="button" onClick={handleTempRegister} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Tiếp tục</button>
                  </>
                )}

                {loginMode === 'recover' && (
                  <>
                    <input value={recoverCode} onChange={(e) => setRecoverCode(e.target.value)} placeholder="Nhập mã khôi phục (VD: KP-ABCD1234)" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <button type="button" onClick={handleRecover} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#475569', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Khôi phục hồ sơ</button>
                  </>
                )}
              </div>
            )}

            {stuStep === 'home' && home && (
              <>
                <div style={cardStyle}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                    <div>
                      <h2 style={{ margin: '0 0 2px', fontSize: 19 }}>Xin chào, {home.student.display_name}!</h2>
                      <div style={{ color: '#516582', fontSize: 14 }}>Lớp {home.student.class_id} · Hôm nay em có <strong>{home.pending_count}</strong> bài kiểm tra cần hoàn thành.</div>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button type="button" onClick={() => loadHome()} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Làm mới</button>
                      <button type="button" onClick={handleStudentLogout} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: 0, background: '#dc2626', color: '#fff', cursor: 'pointer' }}>Đăng xuất</button>
                    </div>
                  </div>
                  {recoveryAlert && <div style={{ marginTop: 10, padding: 10, borderRadius: 10, background: '#eff6ff', color: '#1e3a8a', fontSize: 14 }}>{recoveryAlert}</div>}
                </div>

                {(stuTab === 'home' || stuTab === 'exams') && (
                  <>
                    {stuTab === 'home' && (
                      <div style={cardStyle}>
                        <h3 style={{ margin: '0 0 10px' }}>🔴 BÀI KIỂM TRA CẦN LÀM</h3>
                        {home.pending_exams.length === 0 ? (
                          <div style={{ color: '#516582' }}>Em đã hoàn thành tất cả bài kiểm tra đang mở!</div>
                        ) : home.pending_exams.map((ex: any) => (
                          <div key={ex.batch_id} style={{ border: '2px solid #fca5a5', background: '#fff7f7', borderRadius: 14, padding: 14, marginBottom: 10 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                              <strong>{ex.title}</strong>
                              <span style={{ background: '#fee2e2', color: '#b91c1c', padding: '3px 10px', borderRadius: 999, fontSize: 13, fontWeight: 700 }}>Chưa nộp</span>
                            </div>
                            <div style={{ color: '#516582', fontSize: 14, margin: '6px 0 10px' }}>Lớp {ex.class_id} {ex.due_at ? `· Hạn nộp: ${ex.due_at}` : ''}</div>
                            <button type="button" onClick={() => { setActiveBatch(ex); setStuTab('submit'); }} style={{ minHeight: 48, padding: '10px 16px', borderRadius: 12, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Quét và nộp bài</button>
                          </div>
                        ))}
                      </div>
                    )}

                    <div style={cardStyle}>
                      <h3 style={{ margin: '0 0 10px' }}>Tất cả bài kiểm tra</h3>
                      {home.tree.length === 0 ? (
                        <div style={{ color: '#516582' }}>Chưa có bài kiểm tra đang mở cho lớp {home.student.class_id}.</div>
                      ) : home.tree.map((grp: any) => (
                        <details key={grp.group_key} open={grp.has_pending} style={{ border: '1px solid #d4e0f0', borderRadius: 12, marginBottom: 10, padding: 10 }}>
                          <summary style={{ fontWeight: 700, cursor: 'pointer', minHeight: 36 }}>📁 {grp.label}</summary>
                          <div style={{ marginTop: 10 }}>
                            {grp.subgroups ? grp.subgroups.map((sg: any) => (
                              <div key={sg.term_label} style={{ marginBottom: 10 }}>
                                <div style={{ fontWeight: 700, marginBottom: 6 }}>📂 {sg.term_label}</div>
                                {sg.items.map((it: any) => {
                                  const st = STATUS_STYLE[it.status_code] || STATUS_STYLE.CLOSED;
                                  return (
                                    <div key={it.batch_id} style={{ border: '1px solid #d4e0f0', borderRadius: 10, padding: 10, marginBottom: 6, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                                      <strong>{it.title}</strong>
                                      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                                        <span style={{ background: st.bg, color: st.fg, padding: '3px 10px', borderRadius: 999, fontSize: 13, fontWeight: 700 }}>{it.status_label}</span>
                                        {it.batch_state === 'OPEN' && <button type="button" onClick={() => { setActiveBatch(it); setStuTab('submit'); }} style={{ minHeight: 38, padding: '6px 12px', borderRadius: 10, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>{it.submission ? 'Nộp lại' : 'Nộp bài'}</button>}
                                      </div>
                                    </div>
                                  );
                                })}
                              </div>
                            )) : grp.items.map((it: any) => {
                              const st = STATUS_STYLE[it.status_code] || STATUS_STYLE.CLOSED;
                              return (
                                <div key={it.batch_id} style={{ border: '1px solid #d4e0f0', borderRadius: 10, padding: 10, marginBottom: 6, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                                  <strong>{it.title}</strong>
                                  <span style={{ background: st.bg, color: st.fg, padding: '3px 10px', borderRadius: 999, fontSize: 13, fontWeight: 700 }}>{it.status_label}</span>
                                </div>
                              );
                            })}
                          </div>
                        </details>
                      ))}
                    </div>
                  </>
                )}

                {stuTab === 'submit' && (
                  <div style={cardStyle}>
                    <h3 style={{ margin: '0 0 10px' }}>📷 Quét và nộp bài</h3>
                    {!activeBatch ? (
                      home.open_exams.length === 0 ? <div style={{ color: '#516582' }}>Hiện không có bài kiểm tra nào đang mở.</div> : home.open_exams.map((e: any) => (
                        <button key={e.batch_id} type="button" onClick={() => setActiveBatch(e)} style={{ width: '100%', minHeight: 48, marginBottom: 8, borderRadius: 12, border: '1px solid #d4e0f0', background: '#fff', fontWeight: 700, cursor: 'pointer' }}>{e.title}</button>
                      ))
                    ) : (
                      <>
                        <div style={{ background: '#eff6ff', padding: 10, borderRadius: 10, marginBottom: 12 }}><strong>{activeBatch.title}</strong></div>
                        <div style={{ display: 'flex', gap: 10, marginBottom: 12 }}>
                          <label style={{ flex: 1, minHeight: 48, background: '#1356a8', color: '#fff', borderRadius: 12, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, cursor: 'pointer' }}>
                            📷 Chụp bài trực tiếp
                            <input type="file" accept="image/*" capture="environment" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
                          </label>
                          <label style={{ flex: 1, minHeight: 48, border: '1.5px solid #d4e0f0', borderRadius: 12, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, cursor: 'pointer' }}>
                            🖼️ Chọn ảnh có sẵn
                            <input type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
                          </label>
                        </div>
                        {scanPages.map((p, idx) => (
                          <div key={p.id} style={{ border: '1px solid #d4e0f0', borderRadius: 12, padding: 10, marginBottom: 10 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                              <strong>Trang {idx + 1}</strong>
                              <div style={{ display: 'flex', gap: 6 }}>
                                <button type="button" onClick={() => rotateScan(idx)} style={{ background: '#f8fafc', border: '1px solid #d4e0f0', borderRadius: 8, padding: '4px 10px', cursor: 'pointer' }}>Xoay</button>
                                <button type="button" onClick={() => enhanceScan(idx)} style={{ background: '#f8fafc', border: '1px solid #d4e0f0', borderRadius: 8, padding: '4px 10px', cursor: 'pointer' }}>Làm rõ chữ</button>
                                <button type="button" onClick={() => setScanPages((prev) => prev.filter((_, i) => i !== idx))} style={{ background: '#dc2626', color: '#fff', border: 0, borderRadius: 8, padding: '4px 10px', cursor: 'pointer' }}>Xóa</button>
                              </div>
                            </div>
                            <img src={p.dataUrl} alt={`Trang ${idx + 1}`} style={{ maxWidth: '100%', maxHeight: 220, display: 'block', margin: '8px auto', borderRadius: 8 }} />
                          </div>
                        ))}
                        {scanPages.length > 0 && (
                          <button type="button" disabled={uploading} onClick={handleSubmitPdf} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>
                            {uploading ? 'Đang ghép PDF & nộp bài...' : `✅ Xác nhận nộp bài (${scanPages.length} trang)`}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                )}

                {stuTab === 'results' && (
                  <div style={cardStyle}>
                    <h3 style={{ margin: '0 0 10px' }}>📊 Kết quả của em</h3>
                    {home.results.length === 0 ? <div style={{ color: '#516582' }}>Chưa có bài nộp nào.</div> : home.results.map((it: any) => (
                      <div key={it.batch_id} style={{ border: '1px solid #d4e0f0', borderRadius: 12, padding: 12, marginBottom: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                        <div>
                          <strong>{it.title}</strong>
                          <div style={{ fontSize: 14, color: '#516582' }}>Điểm: <strong>{it.result ? `${it.result.score}/${it.result.max_score}` : '—'}</strong> · {it.status_label}</div>
                        </div>
                        {it.result && !it.review && (
                          <button type="button" onClick={() => setReviewTarget(it.result.publication_id)} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Yêu cầu chấm lại</button>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                <nav style={{ position: 'fixed', left: 0, right: 0, bottom: 0, background: '#fff', borderTop: '1px solid #d4e0f0', display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', zIndex: 30 }}>
                  {([
                    ['home', '🏠', 'Trang chủ'],
                    ['exams', '📝', 'Bài kiểm tra'],
                    ['submit', '📷', 'Nộp bài'],
                    ['results', '📊', 'Kết quả'],
                  ] as const).map(([k, ic, lb]) => (
                    <button key={k} type="button" onClick={() => setStuTab(k)} style={{ minHeight: 62, border: 0, background: 'transparent', color: stuTab === k ? '#1356a8' : '#516582', fontWeight: 700, fontSize: 12, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', cursor: 'pointer' }}>
                      <span style={{ fontSize: 20 }}>{ic}</span>
                      <span>{lb}</span>
                    </button>
                  ))}
                </nav>
              </>
            )}
          </>
        )}

        {/* ======================== TEACHER ======================== */}
        {area === 'teacher' && (
          !tchDash ? (
            <div style={{ ...cardStyle, maxWidth: 460, margin: '0 auto' }}>
              <h2 style={{ margin: '0 0 12px' }}>Đăng nhập Giáo viên (V2.0)</h2>
              <input type="password" value={tchPass} onChange={(e) => setTchPass(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && handleTeacherLogin()} placeholder="Mật khẩu giáo viên" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
              <button type="button" onClick={handleTeacherLogin} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Vào trang quản trị</button>
            </div>
          ) : (
            <>
              <div style={cardStyle}>
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
                  <div>
                    <h2 style={{ margin: 0 }}>Bảng điều khiển Giáo viên · V2.0</h2>
                    <div style={{ fontSize: 13.5, color: '#516582' }}>Đồng bộ gần nhất: {tchDash.stats.last_sync_at || 'Chưa đồng bộ'} ({tchDash.stats.last_sync_source})</div>
                  </div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <button type="button" disabled={syncing} onClick={handleSyncCatalog} style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
                      {syncing ? 'Đang đồng bộ...' : 'Làm mới danh mục'}
                    </button>
                    <button type="button" onClick={handleCheckExamFiles} style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
                      Kiểm tra đề mới
                    </button>
                    <label style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', display: 'flex', alignItems: 'center', fontWeight: 700, fontSize: 14, cursor: 'pointer' }}>
                      Tải CSV CAY_THU_MUC
                      <input type="file" accept=".csv" hidden onChange={(e) => { handleUploadCatalogCsv(e.target.files?.[0]); e.target.value = ''; }} />
                    </label>
                    <label style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', display: 'flex', alignItems: 'center', fontWeight: 700, fontSize: 14, cursor: 'pointer' }}>
                      Nạp thêm HS (Excel/CSV)
                      <input type="file" accept=".xlsx,.xls,.csv,.txt" hidden onChange={(e) => { handleUploadRosterCsv(e.target.files?.[0]); e.target.value = ''; }} />
                    </label>
                    <button type="button" onClick={handleTeacherLogout} style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: 0, background: '#dc2626', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
                      Đăng xuất
                    </button>
                  </div>
                </div>

                {syncError && (
                  <div style={{ marginBottom: 12, padding: 12, borderRadius: 12, background: '#fff7ed', border: '1px solid #fdba74', color: '#9a3412', fontSize: 13.5, lineHeight: 1.5 }}>
                    <strong>Chi tiết chưa tải được cây thư mục tự động:</strong>
                    <div style={{ marginTop: 4 }}>{syncError}</div>
                    <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px dashed #fdba74' }}>
                      <strong>2 cách bật đồng bộ tự động (0 đồng, ~10 giây):</strong>
                      <ol style={{ margin: '4px 0 8px', paddingLeft: 18 }}>
                        <li>
                          Mở <a href="https://docs.google.com/spreadsheets/d/1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk/edit" target="_blank" rel="noreferrer" style={{ color: '#0f4c9a', fontWeight: 700 }}>Google Sheet CAY_THU_MUC</a> (chỉ chứa tên &amp; ID thư mục, không chứa SĐT/học sinh) → <strong>Chia sẻ</strong> → <em>Bất kỳ ai có đường liên kết: Người xem</em> → quay lại bấm <strong>Làm mới danh mục</strong>.
                        </li>
                        <li>
                          Hoặc mở <a href="https://script.google.com/u/0/home/projects/1n27H8YF6RB8ZUy2dIc2e59R-f4KCV-6sRZCIUM5jjjowVwLCGg63GXld/edit" target="_blank" rel="noreferrer" style={{ color: '#0f4c9a', fontWeight: 700 }}>Apps Script Editor</a> → chọn hàm <code>setupAnPhucSystem</code> → bấm <strong>Run → Allow</strong>.
                        </li>
                      </ol>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <input value={customSyncUrl} onChange={(e) => setCustomSyncUrl(e.target.value)} placeholder="Hoặc dán link GAS /exec hoặc link CSV tại đây..." style={{ flex: 1, minWidth: 220, minHeight: 38, padding: '6px 10px', borderRadius: 8, border: '1px solid #fdba74', background: '#fff' }} />
                        <button type="button" disabled={syncing} onClick={handleSaveCustomSyncUrl} style={{ minHeight: 38, padding: '6px 12px', borderRadius: 8, border: 0, background: '#c2410c', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Lưu &amp; Đồng bộ</button>
                      </div>
                    </div>
                  </div>
                )}

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 10 }}>
                  {[
                    ['Lớp', tchDash.stats.total_classes],
                    ['Học sinh', tchDash.stats.total_students],
                    ['Đang mở', tchDash.stats.open_batches],
                    ['Đã nộp', tchDash.stats.submitted_count],
                    ['Chưa nộp', tchDash.stats.unsubmitted_count],
                    ['Chờ chấm', tchDash.stats.pending_grading_count],
                    ['Đã trả', tchDash.stats.published_count],
                    ['Lệch điểm', tchDash.stats.mismatch_count],
                    ['Chấm lại', tchDash.stats.regrade_pending_count],
                  ].map(([lbl, val]) => (
                    <div key={String(lbl)} style={{ background: '#eef4fc', border: '1px solid #d4e0f0', borderRadius: 12, padding: 10 }}>
                      <div style={{ fontSize: 22, fontWeight: 800, color: '#1356a8' }}>{val}</div>
                      <div style={{ fontSize: 12.5, color: '#516582' }}>{lbl}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Quản lý bài kiểm tra &amp; Xem trước giao diện học sinh</h3>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
                    <thead><tr style={{ background: '#eef4fc' }}><th style={{ padding: 8, textAlign: 'left' }}>Lớp</th><th style={{ padding: 8, textAlign: 'left' }}>Tên hiển thị</th><th style={{ padding: 8, textAlign: 'left' }}>Thư mục Drive</th><th style={{ padding: 8 }}>Trạng thái</th><th style={{ padding: 8 }}>Thao tác</th></tr></thead>
                    <tbody>
                      {(tchDash.batches || []).map((b: any) => (
                        <tr key={b.batch_id} style={{ borderBottom: '1px solid #d4e0f0' }}>
                          <td style={{ padding: 8 }}>{b.class_id}</td>
                          <td style={{ padding: 8 }}><strong>{b.display_title}</strong></td>
                          <td style={{ padding: 8, fontSize: 13, color: '#516582' }}>{b.raw_folder_name}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{b.state}</td>
                          <td style={{ padding: 8, display: 'flex', gap: 6, justifyContent: 'center' }}>
                            <button type="button" onClick={() => handleToggleBatch(b.batch_id, b.state === 'OPEN' ? 'CLOSED' : 'OPEN')} style={{ minHeight: 36, padding: '4px 10px', borderRadius: 8, border: 0, background: b.state === 'OPEN' ? '#64748b' : '#1356a8', color: '#fff', cursor: 'pointer' }}>{b.state === 'OPEN' ? 'Đóng' : 'Mở'}</button>
                            <button type="button" onClick={() => handlePreviewStudent(b.class_id)} style={{ minHeight: 36, padding: '4px 10px', borderRadius: 8, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Xem trước</button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {previewData && (
                  <div style={{ marginTop: 12, padding: 12, borderRadius: 12, background: '#f0fdf4', border: '1px solid #86efac' }}>
                    <strong>Xem trước giao diện học sinh Lớp {previewClass}:</strong> {previewData.open_exams.map((x: any) => x.title).join(', ') || 'Chưa có bài mở'}
                  </div>
                )}
              </div>

              <div style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Danh sách học sinh &amp; Nạp thêm</h3>
                {rosterMsg && (
                  <div style={{ marginBottom: 10, padding: '8px 12px', borderRadius: 10, background: rosterMsg.err ? '#fef2f2' : '#f0fdf4', border: `1px solid ${rosterMsg.err ? '#fca5a5' : '#86efac'}`, color: rosterMsg.err ? '#991b1b' : '#166534', fontSize: 13.5, fontWeight: 600 }}>
                    {rosterMsg.text}
                  </div>
                )}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 8, marginBottom: 12 }}>
                  <input value={newStu.class_id} onChange={(e) => setNewStu({ ...newStu, class_id: e.target.value })} placeholder="Lớp (VD: 6B)" style={{ minHeight: 42, padding: '8px 10px', borderRadius: 10, border: '1px solid #d4e0f0' }} />
                  <input value={newStu.display_name} onChange={(e) => setNewStu({ ...newStu, display_name: e.target.value })} placeholder="Họ và tên có dấu" style={{ minHeight: 42, padding: '8px 10px', borderRadius: 10, border: '1px solid #d4e0f0' }} />
                  <input value={newStu.phone_or_pin} onChange={(e) => setNewStu({ ...newStu, phone_or_pin: e.target.value })} placeholder="SĐT PH hoặc 4 số PIN" style={{ minHeight: 42, padding: '8px 10px', borderRadius: 10, border: '1px solid #d4e0f0' }} />
                  <input value={newStu.note} onChange={(e) => setNewStu({ ...newStu, note: e.target.value })} placeholder="Ghi chú (tùy chọn)" style={{ minHeight: 42, padding: '8px 10px', borderRadius: 10, border: '1px solid #d4e0f0' }} />
                  <button type="button" onClick={handleAddSingleStudent} style={{ minHeight: 42, padding: '8px 14px', borderRadius: 10, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>+ Thêm học sinh</button>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
                  <input value={stuClassFilter} onChange={(e) => setStuClassFilter(e.target.value)} placeholder="Lọc nhanh theo lớp hoặc tên..." style={{ minHeight: 38, padding: '6px 10px', borderRadius: 10, border: '1px solid #d4e0f0', minWidth: 220 }} />
                  <span style={{ fontSize: 13, color: '#516582' }}>Hỗ trợ file Excel <code>.xlsx</code> (đọc tự động tab <code>Tat_ca</code> dòng 4 cột B–E) hoặc <code>.csv</code>, tự chống trùng.</span>
                </div>
                <div style={{ overflowX: 'auto', maxHeight: 280, overflowY: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
                    <thead><tr style={{ background: '#eef4fc' }}><th style={{ padding: 7, textAlign: 'left' }}>Lớp</th><th style={{ padding: 7, textAlign: 'left' }}>Họ tên</th><th style={{ padding: 7 }}>Loại</th><th style={{ padding: 7 }}>Trạng thái</th><th style={{ padding: 7, textAlign: 'left' }}>Ghi chú</th></tr></thead>
                    <tbody>
                      {(tchDash.students || [])
                        .filter((st: any) => {
                          const f = stuClassFilter.trim().toLowerCase();
                          return !f || st.class_id.toLowerCase().includes(f) || st.display_name.toLowerCase().includes(f);
                        })
                        .map((st: any) => (
                          <tr key={st.owner_id} style={{ borderBottom: '1px solid #d4e0f0' }}>
                            <td style={{ padding: 7 }}>{st.class_id}</td>
                            <td style={{ padding: 7 }}><strong>{st.display_name}</strong></td>
                            <td style={{ padding: 7, textAlign: 'center' }}>{st.profile_type}</td>
                            <td style={{ padding: 7, textAlign: 'center' }}>{st.status}</td>
                            <td style={{ padding: 7, color: '#516582' }}>{st.note_masked || '—'}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Bài nộp &amp; Đối chiếu Gemini / Dot</h3>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
                    <thead><tr style={{ background: '#eef4fc' }}><th style={{ padding: 8, textAlign: 'left' }}>Học sinh</th><th style={{ padding: 8 }}>Lớp</th><th style={{ padding: 8 }}>Đợt</th><th style={{ padding: 8 }}>Gemini</th><th style={{ padding: 8 }}>Dot</th><th style={{ padding: 8 }}>Trạng thái</th><th style={{ padding: 8 }}></th></tr></thead>
                    <tbody>
                      {(tchDash.submissions || []).map((s: any) => (
                        <tr key={s.submission_id} style={{ borderBottom: '1px solid #d4e0f0' }}>
                          <td style={{ padding: 8 }}>{s.student_name}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{s.class_id}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{s.batch_id}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{s.gemini ? s.gemini.score_raw : '—'}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{s.dot ? s.dot.score_raw : '—'}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>{s.status_label}</td>
                          <td style={{ padding: 8, textAlign: 'center' }}>
                            <button type="button" onClick={() => setAiModal({ submission_id: s.submission_id, batch_id: s.batch_id, version_no: s.version_no, review_round: s.review_round })} style={{ minHeight: 34, padding: '4px 10px', borderRadius: 8, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Nhập điểm</button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Cần giáo viên xử lý ({(tchDash.alerts || []).length})</h3>
                {(tchDash.alerts || []).length === 0 ? <div style={{ color: '#516582' }}>Không có cảnh báo.</div> : tchDash.alerts.map((a: any) => (
                  <div key={a.alert_id} style={{ padding: 10, borderRadius: 10, background: '#ffedd5', marginBottom: 8, fontSize: 14, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div><strong>{a.reason}</strong> — {a.source_refs}</div>
                    {a.submission_id && (
                      <button type="button" onClick={() => handlePublishAlert(a)} style={{ minHeight: 36, padding: '4px 12px', borderRadius: 8, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Duyệt &amp; Công bố</button>
                    )}
                  </div>
                ))}
              </div>
            </>
          )
        )}
      </div>

      {/* Modal nhập điểm AI / Thủ công */}
      {aiModal && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,.55)', display: 'grid', placeItems: 'center', padding: 14, zIndex: 60 }}>
          <div style={{ background: '#fff', borderRadius: 16, padding: 16, width: '100%', maxWidth: 440 }}>
            <h3 style={{ margin: '0 0 10px' }}>Nhập kết quả ({aiModal.submission_id})</h3>
            <select value={aiForm.source} onChange={(e) => setAiForm({ ...aiForm, source: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 8, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 8 }}>
              <option value="GEMINI">GEMINI</option>
              <option value="DOT">DOT</option>
            </select>
            <input placeholder="Điểm (VD: 8,5 hoặc 8.5)" value={aiForm.score} onChange={(e) => setAiForm({ ...aiForm, score: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 8 }} />
            <input placeholder="ID tệp bài đã chấm (tùy chọn)" value={aiForm.result_file_id} onChange={(e) => setAiForm({ ...aiForm, result_file_id: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 10 }} />
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" onClick={handleSaveAiResult} style={{ flex: 1, minHeight: 46, borderRadius: 10, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Lưu &amp; Đối chiếu</button>
              <button type="button" onClick={() => setAiModal(null)} style={{ minHeight: 46, padding: '0 14px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Hủy</button>
            </div>
          </div>
        </div>
      )}

      {/* Modal Yêu cầu chấm lại */}
      {reviewTarget && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,.55)', display: 'grid', placeItems: 'center', padding: 14, zIndex: 60 }}>
          <div style={{ background: '#fff', borderRadius: 16, padding: 16, width: '100%', maxWidth: 460 }}>
            <h3 style={{ margin: '0 0 10px' }}>Yêu cầu chấm lại</h3>
            <input placeholder="Câu số" value={rvForm.question} onChange={(e) => setRvForm({ ...rvForm, question: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 8 }} />
            <input placeholder="Trang số" value={rvForm.page} onChange={(e) => setRvForm({ ...rvForm, page: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 8 }} />
            <input placeholder="Nội dung cần xem lại" value={rvForm.content} onChange={(e) => setRvForm({ ...rvForm, content: e.target.value })} style={{ width: '100%', minHeight: 44, padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 8 }} />
            <textarea rows={3} placeholder="Lý do yêu cầu chấm lại" value={rvForm.reason} onChange={(e) => setRvForm({ ...rvForm, reason: e.target.value })} style={{ width: '100%', padding: 10, borderRadius: 10, border: '1px solid #d4e0f0', marginBottom: 10 }} />
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" onClick={handleSubmitRegrade} style={{ flex: 1, minHeight: 46, borderRadius: 10, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Gửi yêu cầu</button>
              <button type="button" onClick={() => setReviewTarget('')} style={{ minHeight: 46, padding: '0 14px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Hủy</button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div style={{ position: 'fixed', left: '50%', bottom: 76, transform: 'translateX(-50%)', background: toast.err ? '#dc2626' : '#16a34a', color: '#fff', padding: '10px 18px', borderRadius: 12, fontWeight: 600, zIndex: 80, maxWidth: '90vw' }}>
          {toast.msg}
        </div>
      )}
    </div>
  );
};
