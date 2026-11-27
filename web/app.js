// 表示层：前端交互与数据渲染（通过 /api 调用业务逻辑层）
const $ = (s) => document.querySelector(s);
const api = (path) => fetch(path).then((r) => r.json());

function fmt(v) {
  return v === null || v === undefined ? '-' : v;
}

async function loadHealth() {
  const el = $('#dbstatus');
  try {
    const h = await api('/api/health');
    el.textContent = '数据库已连接 · ' + h.database;
    el.className = 'status ok';
    $('#dbVersion').textContent = h.database;
  } catch (e) {
    el.textContent = '数据库连接失败';
    el.className = 'status bad';
  }
}

async function loadStudents() {
  const body = $('#stuTable tbody');
  const res = await api('/api/students');
  const rows = res.data || [];
  body.innerHTML = rows
    .map(
      (r) => `<tr>
        <td>${r.sno}</td><td>${r.sname}</td><td>${r.sex}</td><td>${r.age}</td>
        <td>${r.dept}</td><td>${r.course_cnt}</td><td>${r.avg_grade}</td>
        <td><button data-sno="${r.sno}">成绩单</button></td>
      </tr>`
    )
    .join('');
  $('#stuCount').textContent = rows.length;
  body.querySelectorAll('button[data-sno]').forEach((b) => {
    b.addEventListener('click', () => showDetail(b.dataset.sno));
  });
}

async function loadCourses() {
  const body = $('#courseTable tbody');
  const res = await api('/api/courses/stats');
  const rows = res.data || [];
  body.innerHTML = rows
    .map(
      (r) => `<tr>
        <td>${r.cno}</td><td>${r.cname}</td><td>${r.credit}</td><td>${fmt(r.stu_cnt)}</td>
        <td>${fmt(r.avg_grade)}</td><td>${fmt(r.max_grade)}</td><td>${fmt(r.min_grade)}</td>
      </tr>`
    )
    .join('');
  $('#courseCount').textContent = rows.length;
  const total = rows.reduce((s, r) => s + Number(r.stu_cnt || 0), 0);
  $('#scoreCount').textContent = total;
}

async function showDetail(sno) {
  const res = await api('/api/students/' + sno);
  if (!res.data) return alert('未找到学生 ' + sno);
  const s = res.data;
  $('#modalTitle').textContent = `${s.sname}（${s.sno}）成绩单`;
  $('#modalBody').innerHTML = `
    <p>院系：${s.dept} ｜ 性别：${s.sex} ｜ 年龄：${s.age} ｜
      已获学分：${s.passed_credit} ｜ 平均绩点：${s.gpa}</p>
    <table><thead><tr><th>课程号</th><th>课程名</th><th>学分</th><th>成绩</th></tr></thead>
    <tbody>${s.scores
      .map((c) => `<tr><td>${c.cno}</td><td>${c.cname}</td><td>${c.credit}</td><td>${c.grade}</td></tr>`)
      .join('')}</tbody></table>`;
  $('#modal').hidden = false;
}

$('#modalClose').addEventListener('click', () => ($('#modal').hidden = true));
$('#modal').addEventListener('click', (e) => {
  if (e.target.id === 'modal') $('#modal').hidden = true;
});

$('#addForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target).entries());
  const res = await fetch('/api/students', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  const j = await res.json();
  $('#addMsg').textContent = res.ok ? '新增成功：' + j.sno : '失败：' + j.error;
  if (res.ok) {
    e.target.reset();
    await loadStudents();
  }
});

loadHealth();
loadStudents();
loadCourses();

// 支持通过 URL hash 直接打开学生成绩单（便于截图/演示）: #detail=20240101
function openFromHash() {
  const m = location.hash.match(/^#detail=(\d+)$/);
  if (m) showDetail(m[1]);
}
window.addEventListener('hashchange', openFromHash);
openFromHash();

