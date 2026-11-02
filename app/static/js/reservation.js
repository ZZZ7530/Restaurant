// 檔案用途註記：
// 這個檔案是 Restaurant 前台訂位表單的 JavaScript，負責攔截表單送出並用 fetch() POST 到 /reservations。
// 在整體資料流中，它由 reservation.html 的 scripts block 載入，於瀏覽器端把表單欄位包成 FormData 傳給 Flask。
// 主要串接 reservation.html 的 #reservationForm、#reservationMessage，以及 reservation_routes.py 的 create_reservation()。
// 使用者按下「送出訂位」時，這段程式會送出資料、讀取後端 JSON 回應，並在頁面顯示成功或錯誤訊息。
// 前端重點：preventDefault() 阻止原生換頁送出，FormData 保留 input name 對應的欄位，response.ok 判斷成功或失敗。
// 口試重點：訂位成功/失敗不是重新整理頁面，而是由 fetch() 收到 JSON 後更新 #reservationMessage。

const reservationForm = document.querySelector("#reservationForm");
const reservationMessage = document.querySelector("#reservationMessage");

if (reservationForm) {
  reservationForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(reservationForm);

    try {
      const response = await fetch("/reservations", {
        method: "POST",
        body: formData,
      });
      const result = await response.json().catch(() => ({}));

      if (response.ok) {
        reservationMessage.textContent = result.message || "訂位已送出，店家將盡快確認。";
        reservationMessage.className = "form-message text-success";
        reservationForm.reset();
        return;
      }

      reservationMessage.textContent = result.error || `訂位送出失敗，HTTP ${response.status}`;
      reservationMessage.className = "form-message text-danger";
    } catch (error) {
      reservationMessage.textContent = `訂位送出失敗：${error.message}`;
      reservationMessage.className = "form-message text-danger";
    }
  });
}
