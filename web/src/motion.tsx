// JS motion timing, matching the CSS tokens in style.css (--eo, --d-open, --d-menu, --d-hover, --d-close): the one place the numbers live
export const EASE = [0.22, 1, 0.36, 1] as const;
export const OPEN = { duration: 0.25, ease: EASE }, MENU = { duration: 0.15, ease: EASE }, HOVER = { duration: 0.15, ease: EASE }, CLOSE = { duration: 0.1, ease: EASE };
