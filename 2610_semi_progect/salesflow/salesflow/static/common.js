// common.js : 모든 화면(메인, 영업 목록, 변경 이력, 영업 알림)이 같이 쓰는 도우미 함수 모음입니다.
//   - 숫자/금액 표시, 글자 안전 처리, $.ajax 호출
//   - 상단 내비게이션 바의 알림(종) 아이콘: 3초마다 새 알림 확인 (맨 아래)

// 숫자를 1,234,567 형태로
function fmt(n) {
  return Number(n || 0).toLocaleString("ko-KR", { maximumFractionDigits: 0 });
}

// 금액(달러)을 $1,234,567 형태로. 금액이 없으면 —
function usd(n) {
  if (n === null || n === undefined) return "—";
  return (n < 0 ? "-$" : "$") + fmt(Math.abs(n));
}

// 화면에 글자를 넣기 전에 <, &, " 같은 문자를 안전한 문자로 바꿔 줍니다.
// (고객사 이름에 "Gekko & Co" 처럼 & 가 있어서 꼭 필요합니다)
function esc(value) {
  return String(value === null || value === undefined ? "—" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// 서버에서 JSON 을 가져오는 Ajax 호출 (수업에서 배운 $.ajax 를 한 번 감싼 함수)
// onError 를 안 주면 아무것도 하지 않습니다.
function getJson(url, onSuccess, onError) {
  $.ajax({
    url: url,
    method: "GET",
    dataType: "json",
    cache: false,
    success: onSuccess,
    error: onError || function () {}
  });
}

// 서버가 돌려준 오류 메시지를 꺼냅니다. (없으면 기본 문구)
function errorText(xhr) {
  return (xhr.responseJSON && xhr.responseJSON.message) || "서버 오류가 발생했습니다.";
}

// 'YYYY-MM-DD' 글자에 날수를 더하거나 뺍니다. (시간대 문제가 없게 UTC 로 계산)
function addDays(dateText, days) {
  const p = dateText.split("-");
  const d = new Date(Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2])));
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().substring(0, 10);
}

// 변경 이력의 항목 이름 -> 화면에 보여줄 한글 이름
const FIELD_LABELS = {
  record: "영업 건", sales_agent: "담당자", product: "상품", account: "고객사",
  deal_stage: "영업 단계", engage_date: "영업 시작일", close_date: "계약일", close_value: "계약 금액"
};

// 변경 이력의 값(변경 전/후)을 보기 좋게. 금액은 $ 와 쉼표를 넣어 줍니다.
function showValue(field, value) {
  if (value === null || value === undefined) return "—";
  if (field === "close_value") return esc(usd(Number(value)));
  return esc(value);
}

// 변경 이력 표의 한 줄(<tr>)을 만듭니다.
function historyRow(h) {
  const isCreate = h.change_type === "CREATE";
  return `
    <tr>
      <td>${esc(h.changed_at)}</td>
      <td>${esc(h.opportunity_id)}<br><span class="muted">${esc(h.account || "고객사 미정")} · ${esc(h.product)}</span></td>
      <td><span class="tag ${isCreate ? "tag-create" : "tag-update"}">${isCreate ? "신규 등록" : "수정"}</span></td>
      <td>${esc(FIELD_LABELS[h.field_name] || h.field_name)}</td>
      <td>${showValue(h.field_name, h.old_value)}</td>
      <td>${showValue(h.field_name, h.new_value)}</td>
    </tr>`;
}


// 알림 종류 -> [태그 CSS 이름, 화면 이름]
const ALERT_LABELS = {
  ANOMALY: ["tag-anomaly", "계약 이상"],
  PRICE: ["tag-anomaly", "계약 이상"],     // (이전 버전에서 저장된 알림 종류)
  LOST: ["tag-lost", "계약 실패"]
};

function alertTag(type) {
  const t = ALERT_LABELS[type] || ["tag-stall", type];
  return `<span class="tag ${t[0]}">${t[1]}</span>`;
}

// 알림을 '확인함'으로 표시 (id 가 없으면 전부. alertType 을 주면 그 종류만 전부)
function markAlertsRead(id, alertType, onDone) {
  const url = id ? "/api/alerts/" + id + "/read"
                 : "/api/alerts/read_all" + (alertType ? "?type=" + alertType : "");
  $.ajax({ url: url, method: "POST", dataType: "json", success: function () {
    refreshBell();
    if (onDone) onDone();
  }});
}


// ============================================================
// 상단 알림(종) 아이콘
//   - 3초마다 /api/alerts/summary 로 '확인 안 한 알림 수'와 최근 5건을 가져와 숫자 배지와 목록을 갱신
//   - 새로 도착한 '계약 이상' 알림은 화면 오른쪽 아래에 팝업(토스트)으로 잠깐 보여줌
//     (계약 실패 알림은 시뮬레이터에서 아주 자주 생겨서 팝업 없이 숫자만 올라갑니다)
// ============================================================
let lastAlertId = null;     // 마지막으로 본 알림 번호 (처음 한 번은 팝업 없이 기준만 잡음)

function refreshBell() {
  getJson("/api/alerts/summary", function (d) {
    const n = d.unread_count;
    $("#bellBadge").text(n > 99 ? "99+" : n).toggleClass("hidden", n === 0);
    $("#bellButton").attr("aria-label", "영업 알림 (확인 안 한 알림 " + n + "건)");
    $("#bellCount").text(fmt(n));

    const html = d.latest.map(a => `
      <li>
        <div class="bell-item-head">${alertTag(a.alert_type)}<span class="muted">${esc(a.created_at.substring(5, 16))}</span>
          <button type="button" class="link-btn bell-read" data-id="${a.id}">확인</button></div>
        <div class="bell-item-msg">${esc(a.message)}</div>
      </li>`).join("");
    $("#bellList").html(html || '<li class="muted bell-empty">확인 안 한 알림이 없습니다.</li>');

    if (lastAlertId !== null && d.last_id > lastAlertId) {
      showNewAlerts(lastAlertId);
      $("#bellButton").removeClass("ring");
      setTimeout(function () { $("#bellButton").addClass("ring"); }, 10);     // 종 흔들기 (다시 시작)
    }
    lastAlertId = d.last_id;
  });
}

// lastId 이후에 새로 생긴 알림 중 '계약 이상'만 팝업으로 보여줍니다.
// 한 번에 여러 건이 오면 팝업 하나로 묶어서 보여줍니다. (화면을 가리지 않게)
function showNewAlerts(lastId) {
  getJson("/api/alerts/new?after_id=" + lastId, function (rows) {
    const anomalies = rows.filter(a => a.alert_type === "ANOMALY" || a.alert_type === "PRICE");
    if (anomalies.length === 1) {
      showToast(anomalies[0]);
    } else if (anomalies.length > 1) {
      showToast({ alert_type: "ANOMALY",
                  message: "계약 이상 알림 " + anomalies.length + "건이 도착했습니다. 최근: " + anomalies[0].message });
    }
  });
}

function showToast(a) {
  const $t = $(`
    <div class="toast" role="status">
      <div class="toast-head">${alertTag(a.alert_type)}<b>새 알림</b><button type="button" class="toast-close" aria-label="닫기">×</button></div>
      <div class="toast-msg">${esc(a.message)}</div>
      <a href="/alerts" class="toast-link">알림 페이지에서 보기 →</a>
    </div>`);
  $t.find(".toast-close").on("click", function () { $t.remove(); });
  $("#toastArea").prepend($t);
  $("#toastArea .toast").slice(2).remove();             // 화면을 가리지 않게 최대 2개까지만
  setTimeout(function () { $t.fadeOut(300, function () { $t.remove(); }); }, 6000);
}

$(document).ready(function () {
  if (!$("#bellButton").length) return;

  // 종 아이콘을 누르면 목록 열기/닫기
  $("#bellButton").on("click", function (e) {
    e.stopPropagation();
    const open = $("#bellPanel").hasClass("hidden");
    $("#bellPanel").toggleClass("hidden", !open);
    $(this).attr("aria-expanded", open);
  });
  $("#bellPanel").on("click", function (e) { e.stopPropagation(); });
  $(document).on("click", function () { $("#bellPanel").addClass("hidden"); $("#bellButton").attr("aria-expanded", false); });
  $(document).on("keydown", function (e) { if (e.key === "Escape") $("#bellPanel").addClass("hidden"); });

  $("#bellList").on("click", ".bell-read", function () { markAlertsRead($(this).data("id")); });
  $("#bellReadAll").on("click", function () { markAlertsRead(null); });

  refreshBell();
  setInterval(refreshBell, 3000);

  // ---- 시뮬레이터 버튼 (켜기/끄기, 지금 가상 날짜 표시) ----
  function refreshSim() {
    getJson("/api/sim", function (d) {
      $("#simButton").toggleClass("on", d.running);
      $("#simText").text(d.running ? "시뮬레이터 실행 중" + (d.sim_date ? " · " + d.sim_date : "") + " (누르면 멈춤)" : "시뮬레이터 시작");
    });
  }
  $("#simButton").on("click", function () {
    const running = $(this).hasClass("on");
    $.ajax({
      url: running ? "/api/sim/stop" : "/api/sim/start", method: "POST", dataType: "json",
      success: refreshSim,
      error: function (xhr) { alert(errorText(xhr)); refreshSim(); }
    });
  });
  refreshSim();
  setInterval(refreshSim, 3000);
});
