// 檔案用途註記：
// 這個檔案是 Restaurant 前台共用 JavaScript，目前主要負責首頁 hero 圖片輪播互動。
// 在整體資料流中，它由 base.html 載入，等 HTML 送到瀏覽器後在前端操作畫面元素。
// 主要串接 index.html 的 data-hero-* 標記、home-hero__image 元素，以及 main.css 的 is-active 顯示樣式。
// 使用者打開首頁、點上一張/下一張按鈕、點輪播圓點，或等待自動輪播時會經過這段程式。
// 前端重點：querySelector() 找 HTML 元素，addEventListener() 綁定點擊事件，classList.toggle() 切換顯示狀態。
// 口試重點：首頁輪播是由 HTML 標記、CSS 樣式與 JavaScript class 切換共同完成，不是後端 Flask 直接控制。

document.documentElement.classList.add("js-enabled");

const heroCarousel = document.querySelector("[data-hero-carousel]");

if (heroCarousel) {
  const slides = Array.from(heroCarousel.querySelectorAll(".home-hero__image"));
  const previousButton = document.querySelector("[data-hero-prev]");
  const nextButton = document.querySelector("[data-hero-next]");
  const dots = Array.from(document.querySelectorAll("[data-hero-dot]"));
  const intervalMs = 10000;
  let currentIndex = slides.findIndex((slide) => slide.classList.contains("is-active"));
  let timerId = null;

  if (currentIndex < 0) {
    currentIndex = 0;
  }

  const showSlide = (index) => {
    if (!slides.length) {
      return;
    }

    currentIndex = (index + slides.length) % slides.length;

    slides.forEach((slide, slideIndex) => {
      slide.classList.toggle("is-active", slideIndex === currentIndex);
    });

    dots.forEach((dot, dotIndex) => {
      const isCurrent = dotIndex === currentIndex;
      dot.classList.toggle("is-active", isCurrent);
      dot.setAttribute("aria-current", isCurrent ? "true" : "false");
    });
  };

  const nextSlide = () => {
    showSlide(currentIndex + 1);
  };

  const previousSlide = () => {
    showSlide(currentIndex - 1);
  };

  const restartTimer = () => {
    window.clearInterval(timerId);

    if (slides.length > 1) {
      timerId = window.setInterval(nextSlide, intervalMs);
    }
  };

  previousButton?.addEventListener("click", () => {
    previousSlide();
    restartTimer();
  });

  nextButton?.addEventListener("click", () => {
    nextSlide();
    restartTimer();
  });

  dots.forEach((dot) => {
    dot.addEventListener("click", () => {
      showSlide(Number(dot.dataset.heroDot));
      restartTimer();
    });
  });

  showSlide(currentIndex);
  restartTimer();
}
