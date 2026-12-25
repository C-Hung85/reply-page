---
version: alpha
name: 夜航儀表
description: 深藍黑艙內、琥珀色指示燈、膠囊按鈕
colors:
  background: "#0b1018"
  surface: "#161e2b"
  on-surface: "#e6ecf5"
  on-surface-variant: "#a3b1c6"
  outline: "#5a6a84"
  primary: "#ffb638"
  on-primary: "#1d1300"
  error: "#ff8d7d"
  warning: "#ff8d7d"
  panel: "#22304a"
typography:
  body:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 16px
    lineHeight: 1.65
  title:
    fontFamily: "Consolas, Noto Sans TC, monospace"
    fontSize: 26px
    fontWeight: 700
    letterSpacing: 1px
  heading:
    fontFamily: "Consolas, Noto Sans TC, monospace"
    fontSize: 17px
    fontWeight: 700
    letterSpacing: 2px
  question:
    fontSize: 17px
    fontWeight: 700
  label:
    fontSize: 15px
    fontWeight: 600
rounded:
  sm: 12px
  md: 14px
  lg: 24px
spacing:
  page-width: 860px
  card-gap: 14px
  card-padding: 18px
components:
  page-title:
    textColor: "{colors.primary}"
  round-badge:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.primary}"
    borderColor: "{colors.primary}"
    borderWidth: 1px
    rounded: 9999px
  group-title:
    typography: "{typography.heading}"
    textColor: "{colors.on-surface-variant}"
    borderColor: "{colors.outline}"
    borderWidth: 1px
    borderStyle: dashed
  card:
    borderColor: "#2d3b54"
    shadow: "0 8px 24px rgba(0, 0, 0, 0.45)"
  question:
    typography: "{typography.question}"
  button:
    backgroundColor: "{colors.panel}"
    rounded: 9999px
  button-selected:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    shadow: "0 0 14px rgba(255, 182, 56, 0.45)"
  input:
    backgroundColor: "{colors.background}"
    borderColor: "{colors.outline}"
  notice:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.on-surface}"
  diff-removed:
    textColor: "#ffb0a4"
    backgroundColor: "#4a1f1c"
  diff-added:
    textColor: "#a9f0c0"
    backgroundColor: "#153a26"
---

# 夜航儀表

夜間駕駛艙：整體壓暗，只有琥珀色的指示燈亮著，亮的就是你選定的答案。標題用等寬字，按鈕做成膠囊。
