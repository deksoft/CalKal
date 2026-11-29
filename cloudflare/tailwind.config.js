// build CSS ใหม่ (เมื่อแก้คลาสใน public/j/index.html):
//   npx tailwindcss@3.4.17 -c tailwind.config.js -i ../static/src.css -o public/static/app.css --minify
module.exports = {
  content: ["./public/j/index.html"],
  theme: { extend: { fontFamily: { sans: ["Noto Sans Thai", "ui-sans-serif", "system-ui"] } } },
};
