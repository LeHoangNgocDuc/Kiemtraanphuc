export interface HealthInfo {
  ok: boolean;
  app: string;
  server_time_vn: string;
  timezone: string;
  drive_mode: string;
  pilot_root_folder: string;
  target_google_drive_folder_id: string;
  teacher: { id: number; username: string; full_name: string; role: string } | null;
  student: {
    id: number;
    student_code: string;
    full_name: string;
    grade: string;
    class_name: string;
    login_code: string;
  } | null;
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }
  const resp = await fetch(path, {
    ...options,
    headers,
    credentials: 'include',
  });
  const contentType = resp.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await resp.json() : await resp.text();
  if (!resp.ok) {
    const detail =
      typeof data === 'object' && data && 'detail' in data
        ? String((data as any).detail)
        : `Lỗi máy chủ (${resp.status})`;
    throw new Error(detail);
  }
  return data as T;
}

export function formatVnDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Intl.DateTimeFormat('vi-VN', {
      timeZone: 'Asia/Ho_Chi_Minh',
      dateStyle: 'short',
      timeStyle: 'short',
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export const GRADING_STATUS_LABELS: Record<string, { text: string; pill: string }> = {
  CHUA_NOP: { text: 'Chưa nộp', pill: 'pill-slate' },
  CHUA_NOP_XONG: { text: 'Đang tải ảnh', pill: 'pill-slate' },
  DA_NOP_DU: { text: 'Đã nộp đủ', pill: 'pill-blue' },
  DANG_CHAM: { text: 'Đang chấm', pill: 'pill-blue' },
  DA_CHAM_NHAP: { text: 'Đã chấm nháp', pill: 'pill-amber' },
  CAN_XEM_LAI: { text: 'Cần xem lại', pill: 'pill-red' },
  DA_DOI_SOAT: { text: 'Đã đối soát', pill: 'pill-amber' },
  CO_BAN_SUA_CHO_CONG_BO_LAI: { text: 'Chờ công bố lại bản sửa', pill: 'pill-amber' },
  DA_CONG_BO: { text: 'Đã công bố', pill: 'pill-green' },
};
