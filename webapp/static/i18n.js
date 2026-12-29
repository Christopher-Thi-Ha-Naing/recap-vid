"use strict";

// Burmese for every English text in the page, and for the errors sent by server.py.
// The English text is the key. test_webapp.py checks that none is missing.
const BURMESE = {
  // page
  "Back": "နောက်သို့",
  "Access code": "ဝင်ရောက်ရန် ကုဒ်",
  "It is shown in the window where you started the app on your PC.": "PC မှာ app ဖွင့်ထားတဲ့ window ထဲမှာ ကုဒ်ကို ပြထားပါတယ်။",
  "Open": "ဝင်မယ်",
  "New project": "ပရောဂျက်အသစ်",
  "Name of the video": "ဗီဒီယိုနာမည်",
  "Create": "ဖန်တီးမယ်",
  "No projects yet. Create one to add a video.": "ပရောဂျက် မရှိသေးပါ။ ဗီဒီယိုထည့်ဖို့ ပရောဂျက်တစ်ခု ဖန်တီးပါ။",
  "Stop": "ရပ်မယ်",
  "Video from this phone": "ဒီဖုန်းထဲက ဗီဒီယို",
  "Keep this page open until the upload finishes.": "ဗီဒီယို တင်လို့ပြီးတဲ့အထိ ဒီစာမျက်နှာကို ဖွင့်ထားပါ။",
  "Or a video on the PC": "ဒါမှမဟုတ် PC ထဲက ဗီဒီယို",
  "To list videos already on the PC, put them in the project's inbox folder.": "PC ထဲက ဗီဒီယိုတွေကို ဒီမှာ ပြစေချင်ရင် recap_vid ထဲက inbox ဖိုင်တွဲထဲ ထည့်ပါ။",
  "Videos": "ဗီဒီယိုများ",
  "Hook titles": "Hook ခေါင်းစဉ်များ",
  "Leave one empty for no hook.": "Hook မလိုရင် အလွတ်ထားပါ။",
  "Settings": "ဆက်တင်များ",
  "Hook": "Hook",
  "Show as a title": "ခေါင်းစဉ်အဖြစ် ပြမယ်",
  "Read aloud": "အသံနဲ့ ဖတ်မယ်",
  "Show and read aloud": "ခေါင်းစဉ်ပြပြီး အသံနဲ့ပါ ဖတ်မယ်",
  "Off": "မသုံးပါ",
  "Title time (seconds)": "ခေါင်းစဉ်ပြမယ့် အချိန် (စက္ကန့်)",
  "Length of each part (seconds)": "အပိုင်းတစ်ပိုင်းရဲ့ ကြာချိန် (စက္ကန့်)",
  "Source video per part (minutes)": "အပိုင်းတစ်ပိုင်းမှာ သုံးမယ့် မူရင်းဗီဒီယို (မိနစ်)",
  "Fewer minutes per part means more parts. After the scripts are written, changes to these two apply when you write new scripts.": "မိနစ်လျှော့ရင် အပိုင်းပိုများပါမယ်။ ဇာတ်ညွှန်းရေးပြီးသားဆိုရင် ဒီနှစ်ခုကို ပြောင်းတာက ဇာတ်ညွှန်းအသစ် ရေးမှ အသက်ဝင်ပါမယ်။",
  "Write new scripts": "ဇာတ်ညွှန်းအသစ် ရေးမယ်",
  "Details": "အသေးစိတ်",
  "Delete project": "ပရောဂျက်ကို ဖျက်မယ်",

  // states and steps
  "Add a video": "ဗီဒီယို ထည့်ပါ",
  "Ready": "အသင့်ဖြစ်ပါပြီ",
  "Working": "လုပ်ဆောင်နေပါတယ်",
  "Check the hooks": "Hook တွေကို စစ်ပါ",
  "Stopped by an error": "အမှားကြောင့် ရပ်သွားပါတယ်",
  "Stopped": "ရပ်ထားပါတယ်",
  "Finished": "ပြီးပါပြီ",
  "Listen to the video": "ဗီဒီယိုအသံကို စာသားပြောင်းခြင်း",
  "Plan the parts": "အပိုင်းတွေ စီစဉ်ခြင်း",
  "Polish the text": "စာသား ပြင်ဆင်ခြင်း",
  "Record the voices": "အသံသွင်းခြင်း",
  "Make the subtitles": "စာတန်းထိုး ပြုလုပ်ခြင်း",
  "Make the videos": "ဗီဒီယို ပြုလုပ်ခြင်း",

  // buttons and messages that change
  "Write scripts": "ဇာတ်ညွှန်း ရေးမယ်",
  "Continue": "ဆက်လုပ်မယ်",
  "Make videos": "ဗီဒီယို လုပ်မယ်",
  "Make videos again with changes": "ပြင်ထားတာတွေနဲ့ ဗီဒီယို ပြန်လုပ်မယ်",
  "Part {n}": "အပိုင်း {n}",
  "Download": "ဒေါင်းလုဒ်",
  "Copying the video": "ဗီဒီယိုကို ကူးနေပါတယ်",
  "Uploading {n}%": "ဗီဒီယို တင်နေပါတယ် {n}%",
  "Checking the video": "ဗီဒီယိုကို စစ်နေပါတယ်",
  "Check the settings": "ဆက်တင်တွေကို စစ်ပါ",
  "Something entered is not valid": "ဖြည့်ထားတာတစ်ခု မမှန်ပါ",
  "Something went wrong on the PC": "PC မှာ အမှားတစ်ခု ဖြစ်သွားပါတယ်",
  "Cannot reach the PC. Is the app still running there?": "PC ကို ချိတ်ဆက်လို့ မရပါ။ PC မှာ app ဖွင့်ထားသေးလား စစ်ပါ။",
  "The upload was interrupted. Try again.": "ဗီဒီယိုတင်တာ ပြတ်သွားပါတယ်။ ထပ်ကြိုးစားပါ။",
  "The upload was stopped.": "ဗီဒီယိုတင်တာကို ရပ်လိုက်ပါပြီ။",
  "Write new scripts? This uses Gemini quota. The current videos move to an old folder on the PC.": "ဇာတ်ညွှန်းအသစ် ရေးမှာလား။ Gemini quota ကို သုံးပါမယ်။ လက်ရှိဗီဒီယိုတွေကို PC ထဲက old ဖိုင်တွဲကို ရွှေ့ထားပါမယ်။",
  "Stop this run? You can continue it later.": "ရပ်မှာလား။ နောက်မှ ဆက်လုပ်လို့ ရပါတယ်။",
  "Delete \"{name}\" with its video and all results? This cannot be undone.": "\"{name}\" ကို ဗီဒီယိုနဲ့ ရလဒ်အားလုံးပါ ဖျက်မှာလား။ ပြန်ယူလို့ မရပါ။",
  "Stop the upload?": "ဗီဒီယိုတင်တာကို ရပ်မှာလား။",

  // errors from server.py
  "Please enter the access code": "ဝင်ရောက်ရန် ကုဒ်ကို ထည့်ပါ",
  "Project not found": "ပရောဂျက်ကို ရှာမတွေ့ပါ",
  "Too many wrong codes. Wait 5 minutes.": "ကုဒ်အမှား များနေပါပြီ။ ၅ မိနစ် စောင့်ပါ။",
  "Wrong code": "ကုဒ် မှားနေပါတယ်",
  "Give the project a name": "ပရောဂျက်နာမည် ထည့်ပါ",
  "This project is busy": "ဒီပရောဂျက်က အလုပ်လုပ်နေဆဲပါ",
  "A file is still in use. Close the video and try again.": "ဖိုင်တစ်ခုကို သုံးနေဆဲပါ။ ဗီဒီယိုကို ပိတ်ပြီး ထပ်ကြိုးစားပါ။",
  "Not enough free disk space on the PC": "PC မှာ နေရာလွတ် မလောက်ပါ",
  "This project is already receiving a video": "ဒီပရောဂျက်ထဲကို ဗီဒီယို ထည့်နေဆဲပါ",
  "This project already has a video. Make a new project.": "ဒီပရောဂျက်မှာ ဗီဒီယို ရှိပြီးသားပါ။ ပရောဂျက်အသစ် ဖန်တီးပါ။",
  "This file is not a video with sound": "ဒီဖိုင်က အသံပါတဲ့ ဗီဒီယို မဟုတ်ပါ",
  "The video is empty": "ဗီဒီယိုဖိုင်က အလွတ်ဖြစ်နေပါတယ်",
  "The upload was interrupted": "ဗီဒီယိုတင်တာ ပြတ်သွားပါတယ်",
  "That video is no longer in the inbox folder": "အဲဒီဗီဒီယိုက inbox ဖိုင်တွဲထဲမှာ မရှိတော့ပါ",
  "Add a video first": "ဗီဒီယို အရင်ထည့်ပါ",
  "Write the scripts first": "ဇာတ်ညွှန်း အရင်ရေးပါ",
  "Another project is running. Wait for it to finish.": "တခြားပရောဂျက်တစ်ခု လုပ်နေပါတယ်။ ပြီးတဲ့အထိ စောင့်ပါ။",
  "This project is not running": "ဒီပရောဂျက်က လုပ်ဆောင်နေတာ မဟုတ်ပါ",
  "A hook can have at most 300 characters": "Hook တစ်ခုမှာ စာလုံး ၃၀၀ အထိပဲ ထည့်လို့ရပါတယ်",
  "This part is not ready": "ဒီအပိုင်းက အသင့်မဖြစ်သေးပါ",
};

let language = navigator.language?.startsWith("my") ? "my" : "en";
try {
  language = localStorage.getItem("language") || language;
} catch { /* storage is blocked: the choice lasts until the page closes */ }

function t(text, values = {}) {
  const found = language === "my" ? BURMESE[text] || text : text;
  return found.replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

// Sets a node's text and remembers it, so a language change can update it in place
function label(node, text, values = {}) {
  node.dataset.t = text;
  node.dataset.values = JSON.stringify(values);
  node.textContent = t(text, values);
  return node;
}

function applyLanguage() {
  document.documentElement.lang = language;
  for (const node of document.querySelectorAll("[data-t]")) {
    // In the HTML, data-t is empty and the English text is the key
    label(node, node.dataset.t || node.textContent.trim().replace(/\s+/g, " "), JSON.parse(node.dataset.values || "{}"));
  }
  for (const node of document.querySelectorAll("[data-t-placeholder]")) {
    node.placeholder = t(node.dataset.tPlaceholder);
  }
  const button = document.getElementById("language");
  button.textContent = language === "my" ? "English" : "မြန်မာ";
  button.lang = language === "my" ? "en" : "my";
}

document.getElementById("language").onclick = () => {
  language = language === "my" ? "en" : "my";
  try {
    localStorage.setItem("language", language);
  } catch { /* see above */ }
  applyLanguage();
};
applyLanguage();
