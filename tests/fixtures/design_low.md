---
version: alpha
name: Lower limits
colors:
  background: "#f4f1ea"
  surface: "#fffdf8"
  on-surface: "#22201c"
  outline: "#8a8478"
  primary: "#7a3e12"
typography:
  body:
    fontFamily: "Arial"
    fontSize: 15px
    fontWeight: 100
    lineHeight: 1.4
    letterSpacing: -0.5px
  title:
    fontSize: 20px
    lineHeight: 1.1
  group:
    fontSize: 16px
    lineHeight: 1.1
  small:
    fontSize: 13px
    lineHeight: 1.1
  question:
    fontSize: 13px
    lineHeight: 1.4
  label:
    fontSize: 13px
    lineHeight: 1.1
rounded:
  sm: 0px
  md: 0px
  lg: 0px
  pill: 0px
spacing:
  page-width: 560px
  card-gap: 6px
  card-padding: 8px
components:
  round-badge:
    typography: "{typography.small}"
    rounded: "{rounded.pill}"
    borderWidth: 0px
  group-title:
    typography: "{typography.group}"
    borderWidth: 0px
  card:
    borderWidth: 0px
    shadow: "0 0 0 #22201c"
  question:
    typography: "{typography.question}"
  button:
    rounded: "{rounded.pill}"
    borderWidth: 0px
    shadow: "0 0 0 #22201c"
  button-selected:
    borderWidth: 0px
    shadow: "0 0 0 #22201c"
  input:
    rounded: "{rounded.pill}"
    borderWidth: 0px
  notice:
    borderWidth: 0px
  shot:
    borderWidth: 0px
---

測試用的外觀：每個有範圍的數值都在下限。
