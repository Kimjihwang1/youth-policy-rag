const $ = (id) => document.getElementById(id);
const FAILED = "지금은 답을 만들지 못했어요. 잠시 뒤에 다시 해 주세요.";
const TIMEOUT = 90_000;

// 서버가 준 글은 모두 textContent로 넣는다. 공고에 HTML이 섞여 있어도 그냥 글자로 보인다.
function make(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function addStep(text) {
  finishSteps();
  $("steps").append(make("li", text, "now"));
}

function finishSteps() {
  $("steps").querySelector(".now")?.classList.remove("now");
}

function showMessage(text) {
  $("result").replaceChildren(make("p", text, "message"));
  $("result").hidden = false;
}

function showAnswer(answer) {
  showMessage(answer.message);
  $("result").append(...answer.items.map(makeCard));
}

function makeCard(item) {
  const card = make("article");
  if (item.maybe_closed) card.append(make("p", "마감됐을 수 있어요", "maybe-closed"));
  card.append(make("h2", item.title), make("p", item.org_name, "org"), make("p", item.reason, "reason"));

  const list = make("dl");
  const addRow = (name, ...content) => {
    const value = make("dd");
    value.append(...content);
    list.append(make("dt", name), value);
  };
  addRow("공고 원문", make("mark", item.evidence));
  addRow("신청 기간", item.deadline || "공고에서 확인하세요");
  if (item.checks.length) {
    const checks = make("ul");
    checks.append(...item.checks.map((check) => make("li", check)));
    addRow("확인할 점", checks);
  }
  card.append(list);

  if (/^https?:\/\//.test(item.url ?? "")) {
    const link = make("a", `${item.site}에서 공고 보기`, "source");
    link.href = item.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    card.append(link);
  }
  return card;
}

async function ask(question) {
  const response = await fetch("api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
    signal: AbortSignal.timeout(TIMEOUT),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    return showMessage(typeof body.detail === "string" ? body.detail : FAILED);
  }

  // 한 줄에 JSON 하나씩 온다. 줄 중간에서 끊겨 올 수 있어서 남은 조각은 모아 둔다.
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  let done = false;
  for (;;) {
    const chunk = await reader.read();
    if (chunk.done) break;
    const lines = (rest + chunk.value).split("\n");
    rest = lines.pop();
    for (const data of lines.map((text) => JSON.parse(text))) {
      if (data.step) addStep(data.step);
      if (data.answer) showAnswer(data.answer);
      if (data.error) showMessage(data.error);
      done ||= Boolean(data.answer || data.error);
    }
  }
  if (!done) showMessage(FAILED);
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (question.length < 2 || $("submit").disabled) return;

  $("submit").disabled = true;
  $("submit").textContent = "찾는 중";
  $("examples").hidden = true;
  $("result").hidden = true;
  $("steps").replaceChildren();
  $("steps").hidden = false;
  try {
    await ask(question);
  } catch {
    showMessage(FAILED);
  } finally {
    finishSteps();
    $("submit").disabled = false;
    $("submit").textContent = "정책 찾기";
    $("result").focus({ preventScroll: true });
  }
});

// Enter로 보내고 Shift+Enter로 줄을 바꾼다. 한글을 조합하는 중의 Enter는 보내지 않는다.
$("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("form").requestSubmit();
  }
});

$("examples").addEventListener("click", (event) => {
  if (event.target.tagName !== "BUTTON") return;
  $("question").value = event.target.textContent;
  $("form").requestSubmit();
});

fetch("api/info")
  .then((response) => response.json())
  .then(({ policies, collected }) => {
    if (!collected) return;
    const [year, month, day] = collected.split("-").map(Number);
    $("info").textContent =
      `정부24와 온통청년에서 ${year}년 ${month}월 ${day}일에 받은 공고 ${policies.toLocaleString("ko-KR")}개에서 찾아요.`;
  })
  .catch(() => {});
