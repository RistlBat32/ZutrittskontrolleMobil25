// node image/tests/test_pin_page.mjs - drives the PIN page with a minimal fake browser.
import fs from "fs";
import assert from "assert";
const html = fs.readFileSync(new URL("../rootfs/usr/local/lib/zuko/pin.html", import.meta.url), "utf8");
const script = html.match(/<script>(.*)<\/script>/s)[1];
const flush = () => new Promise(r => setTimeout(r, 5));

async function run(state, answers) {
    const make = () => ({textContent: "", style: {}, kids: [], replaceChildren(...k) { this.kids = k; }, append(...k) { this.kids.push(...k); }});
    const el = {title: make(), out: make(), msg: make(), keys: make()}, posts = [];
    const document = {getElementById: id => el[id], createElement: make, querySelectorAll: () => el.keys.kids};
    const fetch = async (path, o) => {
        if (path === "/state") return {json: async () => ({state})};
        if (!o) return {ok: false, text: async () => ""};
        posts.push([path, JSON.parse(o.body)]);
        const a = answers[path];
        return {ok: !a.error, json: async () => a};
    };
    new Function("document", "fetch", "setInterval", "location", script)(document, fetch, () => {}, {});
    await flush();
    const press = async text => { for (const c of text) el.keys.kids.find(b => b.textContent === c).onclick(); await flush(); };
    const ok = async () => { el.keys.kids.find(b => b.className === "ok").onclick(); await flush(); };
    return {el, posts, press, ok};
}

let t = await run("pin", {"/unlock": {error: "Falsche Eingabe."}});
await t.press("12345666"); assert.equal(t.el.out.textContent, "●●●●●●●●"); await t.ok();
assert.deepEqual(t.posts, [["/unlock", {pin: "12345666"}]]);
assert.equal(t.el.msg.textContent, "Falsche Eingabe."); assert.equal(t.el.out.textContent, "");

t = await run("pin", {"/unlock": {}});  // PIN of an older version
await t.press("123456"); await t.ok(); assert.deepEqual(t.posts, [["/unlock", {pin: "123456"}]]);

t = await run("setup", {"/setup": {recovery: "AAAA-BBBB"}, "/done": {}});
await t.press("111111"); await t.ok(); assert.match(t.el.msg.textContent, /8 Ziffern/); await t.press("11");
await t.ok(); await t.press("22222222"); await t.ok();
assert.equal(t.posts.length, 0); assert.match(t.el.msg.textContent, /nicht überein/);
await t.press("11111111"); await t.ok(); await t.press("11111111"); await t.ok();
assert.equal(t.el.out.textContent, "AAAA-BBBB"); await t.ok();
assert.deepEqual(t.posts.map(p => p[0]), ["/setup", "/done"]);

t = await run("recovery", {"/recover": {}});
await t.press("ABCD2345"); assert.equal(t.el.out.textContent, "ABCD-2345"); await t.ok();
await t.press("12345666"); await t.ok(); await t.press("12345666"); await t.ok();
assert.deepEqual(t.posts, [["/recover", {recovery: "ABCD2345", pin: "12345666"}]]);
// a wrong recovery key is reported, and the message is gone at the next attempt
t = await run("recovery", {"/recover": {error: "Falsche Eingabe."}});
await t.press("AAAA"); await t.ok(); await t.press("12345678"); await t.ok(); await t.press("12345678"); await t.ok();
assert.equal(t.el.msg.textContent, "Falsche Eingabe."); assert.match(t.el.title.textContent, /Wiederherstellung/);
await t.press("BBBB"); await t.ok();
assert.match(t.el.title.textContent, /Neuen PIN/); assert.equal(t.el.msg.textContent, "");
console.log("ok");
