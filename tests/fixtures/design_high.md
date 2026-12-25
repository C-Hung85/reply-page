---
version: alpha
name: Upper limits
colors:
  background: "#eef3f1"
  surface: "#ffffff"
  on-surface: "#14231d"
  outline: "#5a7468"
  primary: "#0b5d43"
typography:
  body:
    fontFamily: "Arial"
    fontSize: 20px
    fontWeight: 900
    lineHeight: 2
    letterSpacing: 2px
  title:
    fontSize: 48px
    lineHeight: 2
  group:
    fontSize: 32px
    lineHeight: 2
  small:
    fontSize: 24px
    lineHeight: 2
  question:
    fontSize: 24px
    lineHeight: 2
  label:
    fontSize: 24px
    lineHeight: 2
rounded:
  sm: 32px
  md: 32px
  lg: 32px
  pill: 9999px
spacing:
  page-width: 960px
  card-gap: 32px
  card-padding: 32px
components:
  round-badge:
    typography: "{typography.small}"
    rounded: "{rounded.pill}"
    borderWidth: 6px
  group-title:
    typography: "{typography.group}"
    borderWidth: 6px
  card:
    borderWidth: 6px
    shadow: "12px 12px 32px #14231d"
  question:
    typography: "{typography.question}"
  button:
    rounded: "{rounded.pill}"
    borderWidth: 6px
    shadow: "12px 12px 32px #14231d"
  button-selected:
    borderWidth: 6px
    shadow: "12px 12px 32px #14231d"
  input:
    rounded: "{rounded.pill}"
    borderWidth: 6px
  notice:
    borderWidth: 6px
  shot:
    borderWidth: 6px
---

測試用的外觀：每個有範圍的數值都在上限。
