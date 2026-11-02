(function () {
  function getToken() {
    return document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
  }

  window.RestaurantCsrf = { getToken };
})();
