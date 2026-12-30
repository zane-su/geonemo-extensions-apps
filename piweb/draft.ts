// One plain-text buffer per turn. No path or execution interface is exposed to Pi.
import { readFileSync, writeFileSync } from "node:fs";
import { Type } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  const file = process.env.PI_WEB_DRAFT!;
  const result = (text: string) => ({ content: [{ type: "text" as const, text }], details: {} });
  pi.registerTool({
    name: "read_draft", label: "读取草稿",
    description: "读取本次对话的唯一代码草稿。用户可能在两次提问间手工修改它。",
    parameters: Type.Object({}),
    async execute() { return result(readFileSync(file, "utf8") || "（空草稿）"); },
  });
  pi.registerTool({
    name: "write_draft", label: "更新草稿",
    description: "用完整的纯文本代码覆盖本对话的草稿，无需路径或 Markdown 围栏。不执行代码。",
    parameters: Type.Object({ text: Type.String() }),
    async execute(_id, { text }) {
      if (!text.trim() || text.length > 16000) throw new Error("草稿长度须为 1 至 16000 个字符");
      writeFileSync(file, text, { encoding: "utf8", mode: 0o600 });
      return result("草稿已更新，共 " + text.length + " 个字符。");
    },
  });
}
