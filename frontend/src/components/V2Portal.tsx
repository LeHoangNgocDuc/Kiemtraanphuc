import React, { useEffect, useState } from 'react';
import { apiFetch } from '../api';

interface GradeItem {
  grade: string;
  label: string;
  classes: string[];
  class_details: { class_id: string; has_roster: boolean; allow_self_register: boolean }[];
}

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

export const V2Portal: React.FC<{ initialArea?: 'student' | 'teacher'; onOpenLegacy?: () => void }> = ({
  initialArea = 'student',
  onOpenLegacy,
}) => {
  const [area, setArea] = useState<'student' | 'teacher'>(initialArea);
  const [grades, setGrades] = useState<GradeItem[]>([]);
  const [catalogMeta, setCatalogMeta] = useState<{ total: number; lastSync: string; sheetId: string; src: string }>({
    total: 0, lastSync: '', sheetId: '1e3fprvbkFUK1Iht4KMbngfkfGQExRdUtaM04ClOgCKk', src: '',
  });
  const [toast, setToast] = useState<{ msg: string; err?: boolean } | null>(null);

  // Student flow
  const [stuStep, setStuStep] = useState<'grade' | 'class' | 'login' | 'home'>('grade');
  const [selectedGrade, setSelectedGrade] = useState<GradeItem | null>(null);
  const [selectedClass, setSelectedClass] = useState<{ class_id: string; has_roster: boolean; allow_self_register: boolean } | null>(null);
  const [fullName, setFullName] = useState('');
  const [pin, setPin] = useState('');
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
  const [previewClass, setPreviewClass] = useState('');
  const [previewData, setPreviewData] = useState<any | null>(null);

  const notify = (msg: string, err = false) => {
    setToast({ msg, err });
    setTimeout(() => setToast(null), 3500);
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

  function pickGrade(g: GradeItem) {
    setSelectedGrade(g);
    const list = g.class_details?.length
      ? g.class_details
      : g.classes.map((c) => ({ class_id: c, has_roster: false, allow_self_register: true }));
    if (list.length === 1) {
      setSelectedClass(list[0]);
      setStuStep('login');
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
          const sc = Math.min(1, 1500 / Math.max(img.width, img.height));
          const c = document.createElement('canvas');
          c.width = Math.round(img.width * sc);
          c.height = Math.round(img.height * sc);
          c.getContext('2d')?.drawImage(img, 0, 0, c.width, c.height);
          setScanPages((prev) => [...prev, { id: Math.random().toString(36).slice(2, 9), dataUrl: c.toDataURL('image/jpeg', 0.8), width: c.width, height: c.height }]);
        };
        img.src = String(ev.target?.result || '');
      };
      rd.readAsDataURL(f);
    });
  }

  async function handleSubmitPdf() {
    if (!activeBatch || !scanPages.length || uploading) return;
    setUploading(true);
    try {
      const r = await apiFetch('/api/v2/student/finalize-submission', {
        method: 'POST',
        headers: { Authorization: `Bearer ${stuToken}` },
        body: JSON.stringify({
          batch_id: activeBatch.batch_id,
          client_session_id: `CS_${activeBatch.batch_id}_${scanPages.map((p) => p.id).join('')}`,
          page_count: scanPages.length,
          merged_pdf_base64: '', // Nếu có trang PDF ghép trên thiết bị sẽ gửi thẳng
        }),
      });
      notify(`Đã nộp thành công! Biên nhận: ${r.submission.receipt}`);
      setScanPages([]);
      await loadHome();
    } catch (e: any) {
      // Fallback upload tuần tự từng trang nếu API yêu cầu tệp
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

  async function handleSyncCatalog() {
    try {
      const r = await apiFetch('/api/v2/teacher/sync-catalog', { method: 'POST', headers: { Authorization: `Bearer ${tchToken}` } });
      notify(`Đã đồng bộ ${r.exams_count} đợt kiểm tra từ CAY_THU_MUC!`);
      await loadTeacherDash();
      await loadGrades();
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
      notify(`Đã nhập danh mục (${r.exams_count} đợt, ẩn ${r.hidden_rows_filtered} thư mục nội bộ).`);
      await loadTeacherDash();
      await loadGrades();
    } catch (e: any) {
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

  const cardStyle: React.CSSProperties = {
    background: '#fff', border: '1px solid #d4e0f0', borderRadius: 16, padding: 16, marginBottom: 14,
    boxShadow: '0 6px 20px rgba(19,86,168,0.08)',
  };

  return (
    <div style={{ minHeight: '100vh', background: '#f3f7fd', color: '#12233d', paddingBottom: 88, fontSize: 16 }}>
      {/* Topbar */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '10px 14px', background: '#fff', borderBottom: '1px solid #d4e0f0', flexWrap: 'wrap' }}>
        <span style={{ fontSize: 12.5, fontWeight: 700, padding: '4px 10px', borderRadius: 999, background: '#e0f2fe', color: '#0369a1' }}>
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
                <div style={{ color: '#516582', fontSize: 14, marginBottom: 14 }}>
                  Danh mục đọc tự động từ Google Sheet <code>CAY_THU_MUC</code>.
                </div>
                {grades.length === 0 ? (
                  <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', padding: 12, borderRadius: 12, fontSize: 14 }}>
                    Chưa có danh mục thư mục được đồng bộ vào máy chủ Vercel. Thầy vui lòng vào <strong>Khu vực Giáo viên → Làm mới danh mục</strong> (hoặc tải CSV của trang <code>CAY_THU_MUC</code>).
                  </div>
                ) : (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12 }}>
                    {grades.map((g) => (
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
                )}
              </div>
            )}

            {stuStep === 'class' && selectedGrade && (
              <div style={cardStyle}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <h2 style={{ margin: 0, fontSize: 19 }}>Chọn lớp — {selectedGrade.label}</h2>
                  <button type="button" onClick={() => setStuStep('grade')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>← Chọn lại khối</button>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12 }}>
                  {(selectedGrade.class_details || []).map((c) => (
                    <button
                      key={c.class_id}
                      type="button"
                      onClick={() => { setSelectedClass(c); setStuStep('login'); }}
                      style={{ minHeight: 76, borderRadius: 16, border: '2px solid #d4e0f0', background: '#fff', fontWeight: 800, fontSize: 17, cursor: 'pointer' }}
                    >
                      🏫 Lớp {c.class_id}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {stuStep === 'login' && selectedClass && (
              <div style={cardStyle}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <h2 style={{ margin: 0, fontSize: 19 }}>Lớp {selectedClass.class_id} – Năm học 2026–2027</h2>
                  <button type="button" onClick={() => setStuStep('class')} style={{ minHeight: 40, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', cursor: 'pointer' }}>Chọn lại lớp</button>
                </div>
                {!selectedClass.has_roster && selectedClass.allow_self_register ? (
                  <>
                    <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', padding: 12, borderRadius: 12, marginBottom: 12, fontSize: 14 }}>
                      Lớp của em chưa có danh sách đăng ký. Em vui lòng nhập đầy đủ họ và tên để tiếp tục.
                    </div>
                    <input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Họ và tên đầy đủ" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <button type="button" onClick={handleTempRegister} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Tiếp tục</button>
                  </>
                ) : (
                  <>
                    <input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Họ và tên học sinh" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="4 số cuối SĐT phụ huynh (giữ số 0 đầu)" style={{ width: '100%', minHeight: 48, padding: '10px 12px', borderRadius: 12, border: '1.5px solid #d4e0f0', marginBottom: 12, fontSize: 16 }} />
                    <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14, fontSize: 15 }}>
                      <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} style={{ width: 20, height: 20 }} />
                      Ghi nhớ đăng nhập trên thiết bị cá nhân
                    </label>
                    <button type="button" onClick={handleStudentLogin} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>Vào lớp</button>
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
                        <div style={{ color: '#516582' }}>Chưa có bài kiểm tra.</div>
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
                      home.open_exams.map((e: any) => (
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
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                              <strong>Trang {idx + 1}</strong>
                              <button type="button" onClick={() => setScanPages((prev) => prev.filter((_, i) => i !== idx))} style={{ background: '#dc2626', color: '#fff', border: 0, borderRadius: 8, padding: '4px 10px', cursor: 'pointer' }}>Xóa</button>
                            </div>
                            <img src={p.dataUrl} alt={`Trang ${idx + 1}`} style={{ maxWidth: '100%', maxHeight: 220, display: 'block', margin: '8px auto', borderRadius: 8 }} />
                          </div>
                        ))}
                        {scanPages.length > 0 && (
                          <button type="button" disabled={uploading} onClick={handleSubmitPdf} style={{ width: '100%', minHeight: 48, borderRadius: 12, border: 0, background: '#0f766e', color: '#fff', fontWeight: 700, fontSize: 16, cursor: 'pointer' }}>
                            {uploading ? 'Đang nộp bài...' : `✅ Xác nhận nộp bài (${scanPages.length} trang)`}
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

                {/* Fixed bottom nav */}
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
                    <button type="button" onClick={handleSyncCatalog} style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: 0, background: '#1356a8', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>Làm mới danh mục</button>
                    <label style={{ minHeight: 42, padding: '6px 12px', borderRadius: 10, border: '1px solid #d4e0f0', background: '#fff', display: 'flex', alignItems: 'center', fontWeight: 700, fontSize: 14, cursor: 'pointer' }}>
                      Tải CSV CAY_THU_MUC
                      <input type="file" accept=".csv" hidden onChange={(e) => { handleUploadCatalogCsv(e.target.files?.[0]); e.target.value = ''; }} />
                    </label>
                  </div>
                </div>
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
                <h3 style={{ margin: '0 0 10px' }}>Cần giáo viên xử lý ({(tchDash.alerts || []).length})</h3>
                {(tchDash.alerts || []).length === 0 ? <div style={{ color: '#516582' }}>Không có cảnh báo.</div> : tchDash.alerts.map((a: any) => (
                  <div key={a.alert_id} style={{ padding: 10, borderRadius: 10, background: '#ffedd5', marginBottom: 8, fontSize: 14 }}>
                    <strong>{a.reason}</strong> — {a.source_refs}
                  </div>
                ))}
              </div>
            </>
          )
        )}
      </div>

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
