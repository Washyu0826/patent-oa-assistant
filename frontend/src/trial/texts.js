/** What the page says differently in the web trial, on top of src/locales. */
const zhTW = {
  nav: { letter: '範例通知函' },
  front: {
    start: '打開範例通知函',
    install: '裝在自己的電腦上',
    source_code: '原始碼',
    terms:
      '這是網頁試用版：通知函是虛構的，說明由裝在個人電腦上的模型寫成，事先錄了下來。要讀自己的通知函，請裝在自己的電腦上。',
    reasons: {
      local_t: '只在自己的電腦上處理',
      local_demo: '安裝版的程式和模型，都在你自己的電腦上。',
    },
  },
  letter: {
    trust_local: '試用版：播放錄好的回答',
    trust_local_hint: '這一頁後面沒有模型。回答是同一套產品事先寫好、錄下來的。',
    trust_keep: '通知函是虛構的',
    trust_keep_hint: '人名、案號和文獻都是編的。',
    trust_mask_hint: '錄的時候也一樣：姓名、地址和電話先遮住，才交給模型。',
    lead: '這份通知函是虛構的，照智慧局的寫法編成。按「看懂這份通知函」，說明會一句一句出來；每一句下面都附上原文，你可以自己對。',
    input: { local_note: '回答是事先錄好的，這一頁沒有把任何東西傳出去。' },
    check: { model: '白話由 AI（{{model}}）寫成。' },
  },
  trial: {
    recorded:
      '這些說明是 {{model}} 在一台裝 {{machine}} 的個人電腦上寫的，{{date}}錄下，當時花了 {{seconds}} 秒。',
    faster: '這裡用 {{speed}} 倍速重播。',
    same_speed: '這裡照原來的速度重播。',
    own_letter: '裝在自己的電腦上，讀你自己的通知函',
    fool_it: '試著騙過它的檢查',
    check: {
      title: '試著騙過它',
      lead: 'AI 寫的每一句，都要先通過一段程式才會顯示。把下面這一句改錯，看它放不放行。',
      sentence: 'AI 寫的說明（可以改）',
      tricks: '或直接試：',
      trick: {
        claim: '換成別的請求項',
        reason: '換一種理由',
        number: '編一個數字',
        all_clear: '說沒有問題',
        document: '捏造一份文獻',
        meaning: '事實都對，意思講錯',
      },
      run: '檢查這一句',
      fetching: '正在下載 Python 到你的瀏覽器，只有第一次要等…',
      checking: '檢查中…',
      failed: '沒有載入完整，請再按一次。',
      removed: '移除：{{reason}}',
      kept: '程式放行：這一句沒有講錯任何查得到的事實。',
      no_second:
        '意思有沒有講偏，程式看不出來。產品裡，模型會只拿這一段原文再讀一遍，多說的、理由不同的就刪掉；這一頁沒有模型，所以少了這一步。',
      second_removed: '再讀一遍後移除：{{reason}}',
      second_note: '這一步是錄好的：模型只拿到這一段原文和這一句，它說兩邊對不上。',
      shortened: '結尾講成了另一種理由，已經剪掉，剩下「{{plain}}」。',
      passage: '這一句依據的原文',
      measured:
        '這裡跑的就是產品裡的那個 Python 檔案。我們把模型寫的句子一句一句改錯來試它，題目是 {{notices}} 份虛構的通知函和 {{passages}} 段真實的審查用語：改錯事實的 {{wrong, number}} 句全部擋下，沒改過的 {{right}} 句全部留下。事實都對、只有意思講錯的，它常常看不出來，{{meaning, number}} 句放行了 {{missed, number}} 句，所以模型還要再讀一遍。',
      code: '看 source_check.py',
    },
  },
};

const en = {
  nav: { letter: 'Sample notice' },
  front: {
    start: 'Open a sample notice',
    install: 'Install it on your own computer',
    source_code: 'Source code',
    terms:
      'This is a web trial: the notice is fictitious, and the explanation was written by a model on a personal computer and recorded. To have your own notice read, install PatentMind on your computer.',
    reasons: {
      local_t: 'Runs on your own computer',
      local_demo: 'Installed, both the program and the model are on your own computer.',
    },
  },
  letter: {
    trust_local: 'Web trial: recorded answers',
    trust_local_hint:
      'There is no model behind this page. The answers were written by the same product beforehand and recorded.',
    trust_keep: 'The notice is fictitious',
    trust_keep_hint: 'Names, case numbers and documents are made up.',
    trust_mask_hint:
      'So it was for the recording: names, addresses and phone numbers were masked before the model saw the text.',
    lead: 'This notice is fictitious, written the way the Taiwanese patent office writes. Press “Explain this notice” and the explanation comes in sentence by sentence, each with the original words under it, so you can compare.',
    input: {
      local_note: 'The answers were recorded beforehand; this page sends nothing anywhere.',
    },
    check: { model: 'Written by AI ({{model}}).' },
  },
  trial: {
    recorded:
      'These explanations were written by {{model}} on a personal computer with an {{machine}} and recorded on {{date}}. It took {{seconds}} seconds. ',
    faster: 'Here they are played {{speed}} times as fast. ',
    same_speed: 'Here they are played at the same speed. ',
    own_letter: 'Install it to have your own notice read',
    fool_it: 'Try to fool its check',
    check: {
      title: 'Try to fool it',
      lead: 'Every sentence the AI writes has to pass a piece of code before anybody sees it. Break the sentence below and see whether it gets through. (The check reads Chinese, so the sentences are in Chinese.)',
      sentence: 'What the AI wrote (you can change it)',
      tricks: 'Or try one of these:',
      trick: {
        claim: 'Name another claim',
        reason: 'Give another reason',
        number: 'Make up a number',
        all_clear: 'Say that all is well',
        document: 'Invent a document',
        meaning: 'Right facts, wrong meaning',
      },
      run: 'Check this sentence',
      fetching: 'Fetching Python for your browser. Only the first time takes a moment…',
      checking: 'Checking…',
      failed: 'It did not load completely. Please press again.',
      removed: 'Removed: {{reason}}',
      kept: 'The code lets it through: the sentence gets no fact wrong that can be looked up.',
      no_second:
        'Whether the meaning has drifted, code cannot tell. In the product the model reads the sentence once more against that one paragraph, and what says more or gives another reason is taken out. This page has no model, so that step is missing here.',
      second_removed: 'Removed after a second reading: {{reason}}',
      second_note:
        'This step was recorded: given only that paragraph and this sentence, the model said that they do not match.',
      shortened: 'Its ending gave another reason and was cut off. What is left: “{{plain}}” ',
      passage: 'The passage this sentence rests on',
      measured:
        'This runs the very Python file the product runs. We broke the sentences the model wrote, one by one, for {{notices}} fictitious notices and {{passages}} passages of real examiners’ wording: all {{wrong, number}} with a wrong fact were stopped and all {{right}} untouched ones kept. Where the facts are right and only the meaning is wrong it often sees nothing: {{missed, number}} of {{meaning, number}} went through, which is why the model reads every sentence a second time.',
      code: 'See source_check.py',
    },
  },
};

export default { 'zh-TW': zhTW, en };
