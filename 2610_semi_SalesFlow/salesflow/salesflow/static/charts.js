// charts.js : 차트(Chart.js)를 쓰는 화면(메인, 영업 목록)이 같이 쓰는 색과 설정
//
// 색 규칙
//   1) 모든 차트가 같은 8가지 색(PALETTE)을 정해진 순서로 씁니다.  -> 차트끼리 색감이 같음
//   2) 한 차트 안에서는 항목마다 다른 색을 씁니다.                   -> 항목 구분이 쉬움
//   3) 같은 대상은 어느 차트에서나 같은 색입니다.
//        영업 단계: Won(수주) = 파랑, Lost(미수주) = 빨강, Prospecting = 노랑, Engaging = 청록
//        상품     : 정가 높은 순서대로 PALETTE 색 (상품별 마진율 카드와 상품별 매출 차트가 같은 색)
//   4) TOP N 순위 차트(담당자 TOP 10, 고객사 TOP 8)는 한 가지 색(파랑)으로, 1위가 가장 진하고 아래로 갈수록 옅게.
//      (항목은 축의 이름으로 구분되므로, 색은 '순위가 높을수록 진하다'는 느낌만 줍니다)
//   이 색 조합은 색약(적록색약 등)인 사람도 구분하기 쉬운지 검사 도구로 확인했습니다. (PROBLEM_LOG D-22)
//   그래도 색만으로 구분하지 않도록 범례, 축 이름, 툴팁을 같이 둡니다.

const PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];
const OTHER_COLOR = "#b9bec8";       // '기타' 묶음은 회색

const STAGE_COLORS = { Prospecting: "#eda100", Engaging: "#1baf7a", Won: "#2a78d6", Lost: "#e34948" };
const STAGE_NAMES = { Prospecting: "Prospecting (발굴)", Engaging: "Engaging (진행)", Won: "Won (수주)", Lost: "Lost (미수주)" };

// 순위 차트용 파랑 단계: 진함(1위) -> 옅음. 가장 옅은 색도 흰 배경에서 보이도록 #86b6ef 까지만 씁니다.
const RANK_RAMP = ["#0d366b", "#104281", "#184f95", "#1c5cab", "#256abf",
                   "#2a78d6", "#3987e5", "#5598e7", "#6da7ec", "#86b6ef"];

// n 개 중 i 번째(0 = 1위) 막대의 색. 항목 수가 몇 개든 진한 색 ~ 옅은 색을 고르게 나눠 씁니다.
function rankColor(i, n) {
  if (n <= 1) return RANK_RAMP[0];
  return RANK_RAMP[Math.round(i * (RANK_RAMP.length - 1) / (n - 1))];
}

const COLOR_ACTUAL = STAGE_COLORS.Won;      // 실제 매출 = 수주 금액이라 Won 과 같은 파랑
const COLOR_FORECAST = PALETTE[1];          // 예측 = 주황 (점선 + 마름모 점으로 모양도 다르게)
const GRID = "#e8edf5";                     // 눈금선 (연하게)


if (typeof Chart !== "undefined") {
  Chart.defaults.font.family = "'Noto Sans KR', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif";
  Chart.defaults.color = "#4c5b71";
}

// 가로 막대 그래프 (항목마다 다른 색). tooltipLabel(ctx) 로 툴팁 문장을 정합니다.
function makeHBarChart(canvasId, tooltipLabel, legend) {
  return new Chart(document.getElementById(canvasId), {
    type: "bar",
    data: { labels: [], datasets: [{
      data: [], backgroundColor: [],
      borderRadius: { topRight: 4, bottomRight: 4 }, borderSkipped: false, maxBarThickness: 20
    }] },
    options: {
      indexAxis: "y",
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: legend || { display: false },        // 축에 이름이 있어 기본은 범례 없음
        tooltip: { callbacks: { label: tooltipLabel } }
      },
      scales: {
        x: { beginAtZero: true, grid: { color: GRID }, ticks: { callback: v => usdShort(v), maxTicksLimit: 5 } },
        y: { grid: { display: false }, ticks: { autoSkip: false } }
      }
    }
  });
}

// 축 눈금용 짧은 금액: 1,200,000 -> $1.2M, 45,000 -> $45K
function usdShort(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return "$" + (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
  if (a >= 1e3) return "$" + (v / 1e3).toFixed(0) + "K";
  return "$" + v;
}

// 항목 목록(rows)으로 막대 차트를 다시 그립니다. colorOf(row, i) 가 막대 색을 정합니다.
function fillBarChart(chart, rows, labelOf, colorOf) {
  chart.data.labels = rows.map(labelOf);
  chart.data.datasets[0].data = rows.map(r => r.revenue);
  chart.data.datasets[0].backgroundColor = rows.map(colorOf);
  chart.update("none");          // "none": 3초마다 갱신할 때 애니메이션이 반복되지 않게
}
