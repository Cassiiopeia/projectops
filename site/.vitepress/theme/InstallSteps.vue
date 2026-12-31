<script setup lang="ts">
// Home page, right under the hero: install per AI tool > first sentence to say
import { computed, ref, shallowRef } from 'vue'
import { useData, withBase } from 'vitepress'

const REPO = 'Cassiiopeia/projectops'
const PROJECT_COMMAND = 'npx projectops'
const FEEDBACK_MILLISECONDS = 2500
// Same commands as the skills section of README.md
const TOOL_COMMANDS = [
  { name: 'Claude Code', command: `claude plugin marketplace add ${REPO}\nclaude plugin install projectops@projectops-marketplace --scope user` },
  { name: 'Codex', command: `codex plugin marketplace add ${REPO}\ncodex plugin add projectops@projectops` },
  { name: 'Antigravity', command: `agy plugin install https://github.com/${REPO}` },
  { name: 'Gemini CLI', command: `gemini extensions install https://github.com/${REPO}` },
  { name: 'Cursor', command: `${PROJECT_COMMAND} --mode skills` },
  { name: 'GitHub Copilot', command: `copilot plugin marketplace add ${REPO}\ncopilot plugin install projectops@projectops-marketplace` },
  { name: 'omp', command: `omp plugin marketplace add ${REPO}\nomp plugin install projectops@projectops-marketplace` },
  { name: 'pi', command: `pi install git:github.com/${REPO}` },
  { name: 'Qwen Code', command: `qwen extensions install ${REPO}:projectops` },
]
const TEXTS = {
  en: {
    title: 'Install it and use it',
    project: 'Run this in your project folder',
    projectNote: 'It asks a few questions, then adds versions, changelogs and deployment to GitHub Actions.',
    tool: 'Add the skills to your AI tool',
    say: 'Restart your AI tool and say',
    sentence: 'Turn this bug into an issue, fix it and open a PR',
    sayNote: 'It writes the issue, names the branch and commits with the issue number.',
    more: 'Step-by-step guide', moreLink: '/getting-started',
    copy: 'Copy', copied: 'Copied', failed: 'Copy failed',
  },
  ko: {
    title: '설치하고 바로 쓰기',
    project: '프로젝트 폴더에서 실행하세요',
    projectNote: '몇 가지만 고르면 버전, 체인지로그, 배포 자동화가 GitHub Actions에 들어갑니다.',
    tool: '쓰는 AI 도구에 스킬을 추가하세요',
    say: 'AI 도구를 다시 켜고 이렇게 말하세요',
    sentence: '이 버그 이슈로 등록하고, 고쳐서 PR까지 올려 줘',
    sayNote: '이슈를 쓰고, 브랜치 이름을 짓고, 이슈 번호를 넣어 커밋합니다.',
    more: '단계별 안내 보기', moreLink: '/ko/getting-started',
    copy: '복사', copied: '복사됨', failed: '복사 실패',
  },
}

const { lang } = useData()
const texts = computed(() => (lang.value.startsWith('ko') ? TEXTS.ko : TEXTS.en))
const pickedTool = shallowRef(TOOL_COMMANDS[0])
const feedback = ref({ text: '', label: '' })

async function copyText(text: string) {
  let isCopied = true
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    isCopied = false // clipboard blocked: the text stays selectable
  }
  feedback.value = { text, label: isCopied ? texts.value.copied : texts.value.failed }
  setTimeout(() => { feedback.value = { text: '', label: '' } }, FEEDBACK_MILLISECONDS)
}
const copyLabel = (text: string) => (feedback.value.text === text ? feedback.value.label : texts.value.copy)
</script>

<template>
  <section class="install-steps">
    <div class="container">
      <h2>{{ texts.title }}</h2>
      <ol>
        <li>
          <h3>{{ texts.project }}</h3>
          <div class="line"><code>{{ PROJECT_COMMAND }}</code><button type="button" @click="copyText(PROJECT_COMMAND)">{{ copyLabel(PROJECT_COMMAND) }}</button></div>
          <p>{{ texts.projectNote }}</p>
        </li>
        <li>
          <h3>{{ texts.tool }}</h3>
          <div class="tools" role="radiogroup" :aria-label="texts.tool">
            <button v-for="tool in TOOL_COMMANDS" :key="tool.name" type="button" role="radio" :aria-checked="tool === pickedTool" @click="pickedTool = tool">{{ tool.name }}</button>
          </div>
          <div class="line"><code>{{ pickedTool.command }}</code><button type="button" @click="copyText(pickedTool.command)">{{ copyLabel(pickedTool.command) }}</button></div>
        </li>
        <li>
          <h3>{{ texts.say }}</h3>
          <div class="line"><q>{{ texts.sentence }}</q><button type="button" @click="copyText(texts.sentence)">{{ copyLabel(texts.sentence) }}</button></div>
          <p>{{ texts.sayNote }} <a :href="withBase(texts.moreLink)">{{ texts.more }}</a></p>
        </li>
      </ol>
    </div>
  </section>
</template>

<style scoped>
.install-steps { padding: 0 24px 56px }
.container { max-width: 1152px; margin: 0 auto }
h2 { font-size: 32px; line-height: 1.25; font-weight: 700; letter-spacing: -.02em; margin-bottom: 24px }
ol { list-style: none; margin: 0; padding: 0; counter-reset: step; border: 1px solid var(--vp-c-divider); border-radius: 16px }
li { counter-increment: step; position: relative; padding: 26px 28px 26px 76px }
li + li { border-top: 1px solid var(--vp-c-divider) }
li::before { content: counter(step); position: absolute; left: 28px; top: 24px; width: 30px; height: 30px; border-radius: 50%; background: var(--vp-c-brand-1); color: #fff; font-weight: 700; display: grid; place-items: center }
h3 { font-size: 19px; font-weight: 700; line-height: 1.4 }
p { margin-top: 12px; color: var(--vp-c-text-2) }
a { color: var(--vp-c-brand-1); font-weight: 600; text-decoration: underline; text-underline-offset: 3px; white-space: nowrap }
.line { display: flex; align-items: center; gap: 12px; margin-top: 14px; padding: 10px 10px 10px 18px; border-radius: 12px; background: #161b2c; color: #f1f3f9 }
.line code, .line q { flex: 1; min-width: 0; overflow-wrap: anywhere; line-height: 1.6 }
.line code { font-family: var(--vp-font-family-mono); font-size: 15px; white-space: pre-wrap }
.line q { font-weight: 600; quotes: none }
.line button { flex: none; min-height: 44px; padding: 0 16px; border-radius: 9px; background: #fff; color: #161b2c; font-size: 14px; font-weight: 700 }
.tools { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px }
.tools button { min-height: 44px; padding: 0 16px; border: 1px solid var(--vp-c-divider); border-radius: 99px; font-size: 15px; font-weight: 600; color: var(--vp-c-text-1) }
.tools button:hover { border-color: var(--vp-c-brand-1) }
.tools button[aria-checked='true'] { background: var(--vp-c-brand-1); border-color: var(--vp-c-brand-1); color: #fff }
button:focus-visible { outline: 3px solid var(--vp-c-brand-2); outline-offset: 2px }
@media (min-width: 640px) { .install-steps { padding: 0 48px 64px } }
@media (min-width: 960px) { .install-steps { padding: 0 64px 72px } }
@media (max-width: 560px) {
  li { padding: 72px 18px 22px }
  li::before { left: 18px; top: 24px }
}
</style>
