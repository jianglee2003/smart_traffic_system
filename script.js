/* ═══════════════════════════════════════════════════════════════════════════
   Smart Traffic Monitor — Frontend Script
   ═══════════════════════════════════════════════════════════════════════════ */

const socket = io();

// ─── State ────────────────────────────────────────────────────────────────────
let currentMode  = 'manual';    // 'manual' | 'auto'
let currentTheme = 'dark';      // 'dark' | 'light'
let activeButton = 0;           // index của action button đang active (0 = none)
let systemStatus = 0;           // từ /update_data/

// ─── Corner definitions ───────────────────────────────────────────────────────
const CORNERS = [
  { id: 1, dir: 'Bắc (North)',   icon: '⬆' },
  { id: 2, dir: 'Tây (West)',    icon: '⬅' },
  { id: 3, dir: 'Nam (South)',   icon: '⬇' },
  { id: 4, dir: 'Đông (East)',   icon: '➡' },
];

const STATUS_LABELS = {
  0: 'Hoạt động bình thường',
  1: 'Người đi bộ xin qua — Làn 1-3',
  2: 'Người đi bộ xin qua — Làn 2-4',
  3: 'Ưu tiên làn đường 1-3',
  4: 'Ưu tiên làn đường 2-4',
  5: 'Đèn vàng nháy — Ban đêm',
};

const STATUS_CLASS = { 0:'normal', 1:'warning', 2:'warning', 3:'priority', 4:'priority', 5:'warning' };
const LIGHT_STATE  = ['green', 'yellow', 'red'];   // 0,1,2

// ─── Toast helper ─────────────────────────────────────────────────────────────
function toast(msg, type = 'info') {
  const container = document.getElementById('toast-container');
  const t = document.createElement('div');
  t.className = `toast ${type}`;
  t.textContent = msg;
  container.appendChild(t);
  requestAnimationFrame(() => { t.classList.add('show'); });
  setTimeout(() => {
    t.classList.remove('show');
    setTimeout(() => t.remove(), 350);
  }, 2800);
}

// ─── Clock ────────────────────────────────────────────────────────────────────
function updateClock() {
  const now = new Date();
  const pad = n => String(n).padStart(2, '0');
  const str = `${pad(now.getDate())}/${pad(now.getMonth()+1)}/${now.getFullYear()}  `
            + `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  document.getElementById('clock').textContent = str;
}
setInterval(updateClock, 1000);
updateClock();

// ─── Theme toggle ─────────────────────────────────────────────────────────────
function toggleTheme() {
  currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', currentTheme);
  const btn = document.getElementById('theme-btn');
  btn.querySelector('.theme-icon').textContent = currentTheme === 'dark' ? '🌙' : '☀️';
  btn.querySelector('.theme-label').textContent = currentTheme === 'dark' ? 'Tối' : 'Sáng';
}

// ─── Mode toggle ──────────────────────────────────────────────────────────────
async function setMode(mode) {
  currentMode = mode;
  document.querySelectorAll('.mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.mode === mode);
  });

  // Blur manual-only controls in auto mode
  document.querySelectorAll('.manual-only').forEach(el => {
    el.classList.toggle('blurred', mode === 'auto');
  });
  // Also disable inputs
  document.querySelectorAll('.config-input, .send-btn').forEach(el => {
    el.disabled = mode === 'auto';
  });
  document.querySelectorAll('.action-btn').forEach(el => {
    el.disabled = mode === 'auto';
  });

  try {
    await fetch('/api/mode', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mode})
    });
    toast(`Đã chuyển sang chế độ ${mode === 'auto' ? 'AUTO (AI)' : 'MANUAL'}`,
          mode === 'auto' ? 'success' : 'info');
  } catch(e) {
    toast('Lỗi kết nối server', 'error');
  }
}

// ─── Action buttons ───────────────────────────────────────────────────────────
async function pressAction(buttonIndex, el) {
  if (currentMode === 'auto') return;

  let newButton;
  if (activeButton === buttonIndex) {
    // Nhấn lại → reset về chế độ bình thường (button 0)
    newButton = 0;
    activeButton = 0;
    el.classList.remove('active');
    toast('Đã về chế độ đếm ngược bình thường', 'info');
  } else {
    // Kích hoạt button mới, bỏ active cũ
    document.querySelectorAll('.action-btn').forEach(b => b.classList.remove('active'));
    newButton = buttonIndex;
    activeButton = buttonIndex;
    el.classList.add('active');
  }

  try {
    const res = await fetch('/api/button', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({button: newButton})
    });
    if (!res.ok) throw new Error();
  } catch(e) {
    toast('Gửi lệnh thất bại', 'error');
  }
}

// ─── Corner config ────────────────────────────────────────────────────────────
async function sendCornerConfig(cornerId) {
  if (currentMode === 'auto') return;
  const green = parseInt(document.getElementById(`green-${cornerId}`).value) || 13;
  const red   = parseInt(document.getElementById(`red-${cornerId}`).value)   || 15;

  if (green < 1 || green > 999 || red < 1 || red > 999) {
    toast('Giá trị thời gian không hợp lệ (1–999s)', 'warning');
    return;
  }

  try {
    const res = await fetch('/api/corner_config', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({corner: cornerId, green, red})
    });
    if (!res.ok) throw new Error();

    const btn = document.getElementById(`send-btn-${cornerId}`);
    btn.classList.add('sent');
    setTimeout(() => btn.classList.remove('sent'), 700);
    toast(`Góc ${cornerId}: xanh=${green}s, đỏ=${red}s`, 'success');
  } catch(e) {
    toast('Gửi cấu hình thất bại', 'error');
  }
}

// ─── Update traffic lights from MQTT data ─────────────────────────────────────
function updateTrafficLights(data) {
  [1,2,3,4].forEach(id => {
    const lightState = data[`light_${id}`];    // 0=green 1=yellow 2=red
    const count      = data[`count_${id}`];

    // Countdown badge
    const badge = document.getElementById(`countdown-${id}`);
    if (badge) {
      badge.textContent = String(count ?? '--').padStart(2, '0');
      badge.dataset.state = LIGHT_STATE[lightState] ?? '';
    }

    // Traffic light bulbs
    ['red','yellow','green'].forEach(color => {
      const bulb = document.getElementById(`bulb-${id}-${color}`);
      if (!bulb) return;

      const isOn = (color === 'red'    && lightState === 2)
                || (color === 'yellow' && lightState === 1)
                || (color === 'green'  && lightState === 0);

      // Night blink mode (status === 5) → only yellow blinks
      if (data.status === 5) {
        bulb.className = `light-bulb ${color}-${color === 'yellow' ? 'on blink' : 'off'}`;
      } else {
        bulb.className = `light-bulb ${color}-${isOn ? 'on' : 'off'}`;
      }
    });
  });
}

function updateSystemStatus(data) {
  const status = data.status ?? 0;
  systemStatus = status;

  const textEl  = document.getElementById('status-text');
  const dotEl   = document.getElementById('status-dot');

  textEl.textContent = STATUS_LABELS[status] ?? 'Không xác định';
  dotEl.className    = `status-indicator ${STATUS_CLASS[status] ?? ''}`;

  // Power
  if (data.power !== undefined) {
    document.getElementById('power-value').textContent = parseFloat(data.power).toFixed(1);
  }

  // op_mode sync (1=auto, 0=manual in some firmwares — adjust as needed)
  if (data.op_mode !== undefined) {
    const modeFromDevice = data.op_mode === 1 ? 'auto' : 'manual';
    // if (modeFromDevice !== currentMode) {
    //   setMode(modeFromDevice);
    // }
  }
}

// ─── Camera update from MQTT ───────────────────────────────────────────────────
function updateCornerCamera(data) {
  const id  = data.corner;
  const img = document.getElementById(`cam-img-${id}`);
  const ts  = document.getElementById(`cam-ts-${id}`);
  const frame = document.getElementById(`cam-frame-${id}`);

  if (data.image && img) {
    img.src = `data:image/jpeg;base64,${data.image}`;
    img.classList.add('loaded');
    const placeholder = frame.querySelector('.camera-placeholder');
    if (placeholder) placeholder.style.display = 'none';
    frame.classList.remove('scanning');
  }

  if (data.timestamp && ts) {
    ts.textContent = data.timestamp;
  }

  // Vehicle count
  const countEl = document.getElementById(`vehicle-count-${id}`);
  if (countEl && data.count !== undefined) {
    countEl.textContent = data.count;
  }

  // Density badge
  const densityEl = document.getElementById(`density-${id}`);
  if (densityEl && data.density !== undefined) {
    densityEl.className = `density-badge ${data.density === 1 ? 'dense' : 'sparse'}`;
    densityEl.innerHTML = data.density === 1
      ? '<span>●</span> Đông'
      : '<span>●</span> Vắng';
  }
}

// ─── SocketIO events ──────────────────────────────────────────────────────────
socket.on('connect', () => {
  toast('Đã kết nối server', 'success');
});

socket.on('disconnect', () => {
  toast('Mất kết nối server', 'error');
});

socket.on('mqtt_status', (data) => {
  const dot   = document.getElementById('mqtt-dot');
  const label = document.getElementById('mqtt-label');
  dot.classList.toggle('connected', !!data.connected);
  label.textContent = data.connected ? 'MQTT OK' : 'MQTT OFF';
});

socket.on('update_data', (data) => {
  updateTrafficLights(data);
  updateSystemStatus(data);
});

socket.on('camera_update', (data) => {
  updateCornerCamera(data);
});

socket.on('mode_change', (data) => {
  if (data.mode && data.mode !== currentMode) {
    setMode(data.mode);
  }
});

socket.on('auto_timing_sent', (snapshot) => {
  const labels = Object.entries(snapshot)
    .map(([k,v]) => `Góc ${k}: ${v ? 'đông(28s)' : 'vắng(13s)'}`)
    .join(' | ');
  toast(`Auto: ${labels}`, 'success');
});

// ─── Demo / Simulation (for testing without hardware) ─────────────────────────
let _demoRunning = false;
function runDemo() {
  if (_demoRunning) return;
  _demoRunning = true;
  const lights = [0, 0, 2, 2];   // corners 1&2 green, 3&4 red
  let tick = 0;

  setInterval(() => {
    tick++;
    const fakeData = {
      power: (15 + Math.random() * 3).toFixed(1),
      op_mode: currentMode === 'auto' ? 1 : 0,
      status: systemStatus,
      count_1: Math.max(0, 13 - tick % 15),
      count_2: Math.max(0, 13 - tick % 15),
      count_3: Math.max(0, 15 - tick % 17),
      count_4: Math.max(0, 15 - tick % 17),
      light_1: lights[0],
      light_2: lights[1],
      light_3: lights[2],
      light_4: lights[3],
    };

    if (tick % 15 === 0) {
      // switch green↔red
      lights[0] = lights[0] === 0 ? 2 : 0;
      lights[1] = lights[1] === 0 ? 2 : 0;
      lights[2] = lights[2] === 0 ? 2 : 0;
      lights[3] = lights[3] === 0 ? 2 : 0;
    }

    updateTrafficLights(fakeData);
    document.getElementById('power-value').textContent =
      parseFloat(fakeData.power).toFixed(1);
  }, 1000);
}

// Auto-start demo mode (remove this line when using real hardware)
// runDemo();

// ─── Keyboard shortcuts ───────────────────────────────────────────────────────
document.addEventListener('keydown', (e) => {
  if (e.ctrlKey && e.key === 'd') { e.preventDefault(); runDemo(); toast('Demo mode bật', 'info'); }
  if (e.ctrlKey && e.key === 't') { e.preventDefault(); toggleTheme(); }
});
