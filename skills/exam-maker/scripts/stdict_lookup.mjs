// 국립국어원 표준국어대사전 Open API 조회 도구.
// 명령줄 조회:      node stdict_lookup.mjs 날- 책가방 한
// MCP 서버(stdio): node stdict_lookup.mjs
// 인증 키: 환경 변수 STDICT_API_KEY, 또는 STDICT_KEY_FILE이 가리키는 파일의 STDICT_API_KEY=... 줄.
// 키 파일을 지정하지 않으면 ~/.ai-profile/keys/korean-stdict.env 를 본다.
// 낱말이나 접사 하나씩만 보낸다. 시험 문장은 보내지 않는다.
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";

const KEY_FILE = process.env.STDICT_KEY_FILE || join(homedir(), ".ai-profile", "keys", "korean-stdict.env");
const API = "https://kdict.korean.go.kr/standard/api/search.do";

function apiKey() {
  if (process.env.STDICT_API_KEY) return process.env.STDICT_API_KEY;
  const m = readFileSync(KEY_FILE, "utf8").match(/^STDICT_API_KEY=([0-9A-Fa-f]{32})\s*$/m);
  if (!m) throw new Error("STDICT_API_KEY를 찾지 못했다: " + KEY_FILE);
  return m[1];
}

async function search(word, num = 20) {
  const raw = String(word).trim();
  if (!raw || /\s/.test(raw) || raw.length > 20) {
    return `조회 거부: 낱말이나 접사 하나만 넣는다(공백 없이 20자 이하). 받은 값: "${raw}"`;
  }
  // 올림말 검색은 붙임표를 빼고 한다. '날-'은 '날'로 찾아야 접사 '날-'이 나온다.
  const q = raw.replace(/^-+|-+$/g, "");
  const url = `${API}?key=${apiKey()}&q=${encodeURIComponent(q)}&req_type=json&num=${num}`;
  const res = await fetch(url, { signal: AbortSignal.timeout(20000) });
  const body = (await res.text()).trim();
  const today = new Date().toISOString().slice(0, 10);
  if (!res.ok) return `표준국어대사전 조회 실패(HTTP ${res.status}): ${q}`;
  if (!body) return `표준국어대사전에 '${q}' 올림말 없음 (조회일 ${today})`;
  let data;
  try {
    data = JSON.parse(body);
  } catch {
    return `표준국어대사전 응답을 읽지 못함: ${body.slice(0, 200)}`;
  }
  if (data.error) return `표준국어대사전 오류 ${data.error.error_code}: ${data.error.message}`;
  const items = [].concat(data.channel?.item ?? []);
  if (!items.length) return `표준국어대사전에 '${q}' 올림말 없음 (조회일 ${today})`;
  const lines = items.map((it) => {
    const s = it.sense ?? {};
    const no = it.sup_no && it.sup_no !== "0" ? it.sup_no : "";
    return `- ${it.word}${no} 「${it.pos || "품사 없음"}」 ${s.definition ?? ""} (${s.type ?? ""}) ${s.link ?? ""}`;
  });
  return (
    `표준국어대사전 '${q}' 검색 결과 ${data.channel.total}건 (조회일 ${today})\n` +
    `올림말의 붙임표(-)는 사전이 표시한 구성 요소 경계, 끝이나 앞의 붙임표는 접사·어미 표시다.\n` +
    lines.join("\n")
  );
}

const TOOL = {
  name: "stdict_search",
  description:
    "국립국어원 표준국어대사전에서 낱말이나 접사 하나를 찾아 올림말(붙임표로 구성 요소 경계 표시), 품사(명사·접사·관형사 등), 뜻풀이를 돌려준다. " +
    "형태소 분석을 확인할 때 쓴다. 접사는 '날-', '-음'처럼 넣어도 되고 '날', '음'으로 넣어도 된다. 문장은 넣지 않는다.",
  inputSchema: {
    type: "object",
    properties: {
      word: { type: "string", description: "찾을 낱말이나 접사 하나. 예: 책가방, 날-, -음, 한" },
      num: { type: "integer", description: "결과 수(10~100, 기본 20)", minimum: 10, maximum: 100 },
    },
    required: ["word"],
  },
};

if (process.argv.length > 2) {
  for (const w of process.argv.slice(2)) console.log(await search(w), "\n");
  process.exit(0);
}

const send = (msg) => process.stdout.write(JSON.stringify(msg) + "\n");
const rl = createInterface({ input: process.stdin });
rl.on("line", async (line) => {
  if (!line.trim()) return;
  let req;
  try {
    req = JSON.parse(line);
  } catch {
    return;
  }
  const { id, method, params } = req;
  if (id === undefined) return; // 알림에는 답하지 않는다
  try {
    if (method === "initialize") {
      send({
        jsonrpc: "2.0",
        id,
        result: {
          protocolVersion: params?.protocolVersion ?? "2024-11-05",
          capabilities: { tools: {} },
          serverInfo: { name: "stdict", version: "1.0.0" },
        },
      });
    } else if (method === "tools/list") {
      send({ jsonrpc: "2.0", id, result: { tools: [TOOL] } });
    } else if (method === "tools/call") {
      if (params?.name !== TOOL.name) throw new Error("알 수 없는 도구: " + params?.name);
      const text = await search(params.arguments?.word, params.arguments?.num);
      send({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text }] } });
    } else if (method === "ping") {
      send({ jsonrpc: "2.0", id, result: {} });
    } else {
      send({ jsonrpc: "2.0", id, error: { code: -32601, message: "Method not found: " + method } });
    }
  } catch (e) {
    send({ jsonrpc: "2.0", id, result: { content: [{ type: "text", text: "오류: " + e.message }], isError: true } });
  }
});
