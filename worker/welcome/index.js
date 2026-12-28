// Instant welcome for new members of the MP Pokemon / Team Nakayoshi group.
// Telegram pushes "chat_member" updates here (webhook). For each person who joins, the bot tags them in
// the rules topic and the intro topic. Free Cloudflare Workers plan; secrets: ADMIN_BOT_TOKEN.
const CHAT_ID = -1002721945854;
const RULES_THREAD = 25679;
const INTRO_THREAD = 17581;

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

async function expectedSecret(token) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("welcome:" + token));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

async function send(env, thread, text) {
  // thread null = the General topic (Telegram wants no thread id there).
  const body = { chat_id: CHAT_ID, text, parse_mode: "HTML", link_preview_options: { is_disabled: true } };
  if (thread) body.message_thread_id = thread;
  const r = await fetch(`https://api.telegram.org/bot${env.ADMIN_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) console.log("send failed", thread, await r.text());
}

export default {
  async fetch(request, env) {
    if (request.method !== "POST") return new Response("ok");
    const got = request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "";
    if (got !== (await expectedSecret(env.ADMIN_BOT_TOKEN))) return new Response("forbidden", { status: 403 });
    let u;
    try { u = await request.json(); } catch { return new Response("ok"); }
    const cm = u.chat_member;
    // Always answer 200 so Telegram never re-sends (which would greet someone twice).
    if (!cm || cm.chat?.id !== CHAT_ID) return new Response("ok");
    const before = cm.old_chat_member?.status, after = cm.new_chat_member?.status;
    const user = cm.new_chat_member?.user;
    const joined = ["left", "kicked"].includes(before) && ["member", "restricted"].includes(after);
    if (!joined || !user || user.is_bot) return new Response("ok");
    const name = [user.first_name, user.last_name].filter(Boolean).join(" ") || user.username || "there";
    const tag = `<a href="tg://user?id=${user.id}">${esc(name)}</a>`;
    await send(env, null,
      `👋 Welcome to Nakayoshi, ${tag}!\n\n` +
      "We're a community of competitive Pokémon TCG players improving together, from first leagues to Regionals runs.\n\n" +
      "🎯 <b>What you'll find here</b>\n" +
      "• Japan City League winning lists (with matchups)\n" +
      "• Major tournament results and a weekly meta summary\n" +
      "• Expanded and GLC decklists\n" +
      "• SG league alerts, check-in times and deck reminders\n" +
      "• Regionals, IC, Japan and Korea registration updates\n" +
      "• Evening online tournaments and SG card show alerts\n\n" +
      "🤝 <b>Our spirit</b>\n" +
      "Nakayoshi (仲良し) means good friends. Ask anything, share lists, talk through losses, celebrate wins. No question is too basic.\n\n" +
      "✅ <b>Start here</b>\n" +
      "1. Read the rules in the Rules tab\n" +
      "2. Say hi in the Intro tab\n" +
      "3. Explore the tabs and jump in!\n\n" +
      "Glad to have you. Let's do better together! 💪");
    await send(env, RULES_THREAD,
      `👋 Welcome to <b>MP Pokemon / Team Nakayoshi</b>, ${tag}!\n\n` +
      "Please take a moment to read the group rules in this topic and abide by them, " +
      "so the chat stays friendly and fun for everyone. 🙏");
    await send(env, INTRO_THREAD,
      `✨ Hi ${tag}! We'd love to get to know you. Please introduce yourself here in this format:\n\n` +
      "- Nickname:\n- Age:\n- Favorite Pokemon:\n- Goals in Pokemon TCG:\n- Fun Fact About Yourself:\n" +
      "- Collection Focus:\n- How long have you played the TCG:");
    return new Response("ok");
  },
};
