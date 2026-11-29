// สร้าง static/app.css ใหม่หลังแก้คลาสในหน้าเว็บ:
//   npx tailwindcss@3.4.17 -i static/src.css -o static/app.css --minify
module.exports = {
  content: ["./app.py", "./secret_chat.py"],
  theme: { extend: { fontFamily: { sans: ["Noto Sans Thai", "ui-sans-serif", "system-ui"] } } },
};
