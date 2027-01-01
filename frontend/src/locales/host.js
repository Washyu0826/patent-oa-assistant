/**
 * Where the model runs, for somebody who opened the page from another computer: the host of
 * their organisation. On top of the other texts; `lib/i18n.js` decides by the page's address.
 */
const zhTW = {
  front: {
    terms: '拍一張照就能讀。只在單位的主機上處理，看完不留。',
    reasons: {
      local_t: '只在單位的主機上處理',
      local_b:
        '模型裝在單位自己的主機，通知函不交給雲端 AI 業者。看完不留，只記幾筆看不出內容的使用紀錄。',
      local_demo: '程式和模型都在單位的主機上。',
    },
  },
  letter: {
    trust_local: '只在單位的主機上處理',
    trust_local_hint: '模型裝在單位的主機裡，通知函不交給雲端 AI 業者。',
    input: {
      local_note: '只在單位的主機上處理，不交給雲端 AI 業者，看完不留。',
      photo_hint:
        '手機連上單位的網路，打開這一頁就能直接拍。照片一次讀一頁，好幾頁的請用掃描的 PDF。',
    },
    privacy: {
      who_b: '你單位主機上的 PatentMind。通知函不會傳到單位外面，也沒有人替你保管。',
      kept_b:
        '通知函和說明看完就丟。留下兩種看不出內容的紀錄：使用紀錄有時間、你的帳號或訪客代號、用了哪個模型和一串核對碼；連線紀錄有時間和你電腦的網路位址。你下載的文件要自己刪。',
      ask_b: '關掉這一頁，內容就不在了。那兩種紀錄由單位保管，想查或想刪，請找管理這台主機的人。',
    },
    issues: {
      no_answer_body:
        '單位的主機可能正忙。過幾分鐘再試一次；還是一樣，請告訴管理主機的人。原文都列在下面，期限也不受影響。',
    },
    check: { model: '白話由 AI（{{model}}）在單位的主機上寫成。' },
  },
};

const en = {
  front: {
    terms:
      'A photo is enough. The notice is processed on your organisation’s own server and not kept.',
    reasons: {
      local_t: 'The notice stays on your organisation’s server',
      local_b:
        'The model that reads it is installed on that server, so no cloud AI provider sees it. Nothing is kept but a few usage records that do not show what the notice says.',
      local_demo: 'Program and model are both on your organisation’s server.',
    },
  },
  letter: {
    trust_local: 'Processed on your organisation’s server',
    trust_local_hint:
      'The model that reads the notice is installed on your organisation’s server. No cloud AI provider receives it.',
    input: {
      local_note:
        'Processed on your organisation’s server only. No cloud AI provider receives it, and it is not kept.',
      photo_hint:
        'With your phone on your organisation’s network, open this page and take the photo there. One page per photo; for several pages use a scanned PDF.',
    },
    privacy: {
      who_b:
        'PatentMind on your organisation’s own server. The notice is not sent outside, and nobody keeps it for you.',
      kept_b:
        'The notice and the explanation are dropped. Two kinds of record remain, and neither shows what the notice says: usage records (the time, your account or a visitor code, the model used and a check code) and connection records (the time and the network address of your computer). Documents you download are yours to delete.',
      ask_b:
        'Close this page and the notice is gone. Your organisation keeps those two kinds of record: to see or delete yours, ask whoever looks after the server.',
    },
    issues: {
      no_answer_body:
        'The server may be busy. Try again in a few minutes; if it stays like this, tell whoever looks after it. The original text is listed below and the deadline is not affected.',
    },
    check: { model: 'Written by AI ({{model}}) on your organisation’s server.' },
  },
};

export default { 'zh-TW': zhTW, en };
