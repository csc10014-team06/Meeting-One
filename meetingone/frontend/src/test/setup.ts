import "@testing-library/jest-dom/vitest";

// jsdom has no layout: scrolling is a no-op in tests
Element.prototype.scrollIntoView = function scrollIntoView() {};

// Radix Select uses pointer capture, which jsdom does not implement
if (!Element.prototype.hasPointerCapture) {
  Element.prototype.hasPointerCapture = () => false;
  Element.prototype.releasePointerCapture = () => {};
  Element.prototype.setPointerCapture = () => {};
}
