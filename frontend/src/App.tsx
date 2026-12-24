import { useEffect, useState } from 'react';
import { BookOpenCheck, GraduationCap, School } from 'lucide-react';
import { apiFetch, type HealthInfo } from './api';
import { StudentPortal } from './components/StudentPortal';
import { TeacherPortal } from './components/TeacherPortal';
import { V2Portal } from './components/V2Portal';

export function App() {
  const params = new URLSearchParams(window.location.search);
  const initialBatchFromLink =
    params.get('dot') ||
    (window.location.pathname.startsWith('/nop-bai/')
      ? decodeURIComponent(window.location.pathname.replace('/nop-bai/', '').trim())
      : '');
  const defaultArea: 'student' | 'teacher' =
    window.location.pathname.startsWith('/giao-vien') || params.get('khu') === 'giao-vien'
      ? 'teacher'
      : 'student';

  const [useLegacy, setUseLegacy] = useState(params.get('ban') === 'v1' || Boolean(initialBatchFromLink));
  const [area, setArea] = useState<'student' | 'teacher'>(defaultArea);
  const [health, setHealth] = useState<HealthInfo | null>(null);

  async function refreshHealth() {
    try {
      const info = await apiFetch<HealthInfo>('/api/health');
      setHealth(info);
    } catch {
      // máy chủ chưa phản hồi
    }
  }

  useEffect(() => {
    refreshHealth();
  }, []);

  if (!useLegacy) {
    return (
      <V2Portal
        initialArea={defaultArea}
        onOpenLegacy={() => setUseLegacy(true)}
      />
    );
  }

  return (
    <div>
      {/* Thanh cảnh báo rõ ràng đây là môi trường Pilot độc lập */}
      <div className="pilot-banner">
        <div>
          <span className="pilot-badge">BẢN THỬ ĐỘC LẬP (PILOT)</span>{' '}
          Kho lưu trữ: <strong>{health?.pilot_root_folder || 'Studio_BTVN_Pilot'}</strong> • Không chạm dữ liệu &amp; bảng điểm web cũ
        </div>
        <div>
          Múi giờ chuẩn: <strong>Giờ Việt Nam (GMT+7)</strong>
        </div>
      </div>

      <header className="app-header">
        <div className="header-inner">
          <div className="brand-title">
            <BookOpenCheck size={26} aria-hidden="true" />
            <span>AN PHÚC EDUCATION — NỘP BÀI &amp; TRẢ BÀI</span>
          </div>

          <nav className="nav-switcher" aria-label="Chuyển khu vực">
            <button
              type="button"
              className={`btn ${area === 'student' ? 'btn-active' : 'btn-ghost'}`}
              onClick={() => setArea('student')}
            >
              <GraduationCap size={19} aria-hidden="true" /> Khu vực Học sinh
            </button>
            <button
              type="button"
              className={`btn ${area === 'teacher' ? 'btn-active' : 'btn-ghost'}`}
              onClick={() => setArea('teacher')}
            >
              <School size={19} aria-hidden="true" /> Khu vực Giáo viên
            </button>
          </nav>
        </div>
      </header>

      <main className="main-container">
        {area === 'student' ? (
          <StudentPortal
            student={health?.student || null}
            initialBatchCode={initialBatchFromLink}
            onAuthChanged={refreshHealth}
          />
        ) : (
          <TeacherPortal
            teacher={health?.teacher || null}
            onAuthChanged={refreshHealth}
          />
        )}
      </main>
    </div>
  );
}

export default App;
