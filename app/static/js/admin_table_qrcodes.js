// 檔案用途註記：
// 這個檔案是 Restaurant 後台桌號 QR Code 頁的 JavaScript，負責把每張卡片的 data-url 轉成 QR Code 圖片並提供下載。
// 在桌邊點餐流程中，它由 admin/table_qrcodes.html 載入，搭配 QRCode.js 產生可列印到桌上的點餐 QR Code。
// 主要串接 admin/table_qrcodes.html 的 data-qrcode-card、data-qrcode-target、data-qrcode-download 與外部 QRCode.js。
// 使用者在後台桌號 QR Code 頁下載 QR Code 時，會執行這裡的 canvas/img 轉下載流程。
// 前端重點：QR Code 的 text 是 table.order_url，也就是 /table-order/<table_number> 的完整網址。
// 口試重點：QR 圖只負責讓客人打開正確桌號網址，真正驗證桌位仍由 Flask route 和 TableService 完成。

(function () {
    const cards = document.querySelectorAll("[data-qrcode-card]");

    function getQrImageData(card) {
        const canvas = card.querySelector("canvas");
        if (canvas) {
            return canvas.toDataURL("image/png");
        }

        const image = card.querySelector("img");
        return image ? image.src : "";
    }

    cards.forEach((card) => {
        const target = card.querySelector("[data-qrcode-target]");
        const downloadButton = card.querySelector("[data-qrcode-download]");
        const url = target.dataset.url;

        if (!window.QRCode) {
            target.textContent = "QRCode.js 載入失敗，請確認網路連線。";
            downloadButton.classList.add("disabled");
            return;
        }

        new QRCode(target, {
            text: url,
            width: 180,
            height: 180,
            colorDark: "#111827",
            colorLight: "#ffffff",
            correctLevel: QRCode.CorrectLevel.H,
        });

        downloadButton.addEventListener("click", (event) => {
            event.preventDefault();
            const imageData = getQrImageData(card);
            if (!imageData) {
                return;
            }

            const link = document.createElement("a");
            link.href = imageData;
            link.download = downloadButton.dataset.filename || "table-qrcode.png";
            document.body.appendChild(link);
            link.click();
            link.remove();
        });
    });
})();
