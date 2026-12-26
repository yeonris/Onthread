// npm i gpt-tokenizer 후 실행. GPT용 토크나이저라 Claude의 실제 토큰 수와는 다를 수 있다.
const {countTokens} = require('gpt-tokenizer/encoding/o200k_base');
const o = JSON.parse(require('fs').readFileSync(__dirname + '/out.json'));
for (const n in o) console.log(n, Object.fromEntries(Object.entries(o[n]).map(([k, v]) => [k, countTokens(v)])));
