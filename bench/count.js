// Run npm i gpt-tokenizer first. This is a GPT tokenizer, so Claude's real token counts can differ.
const {countTokens} = require('gpt-tokenizer/encoding/o200k_base');
const o = JSON.parse(require('fs').readFileSync(__dirname + '/out.json'));
for (const n in o) console.log(n, Object.fromEntries(Object.entries(o[n]).map(([k, v]) => [k, countTokens(v)])));
