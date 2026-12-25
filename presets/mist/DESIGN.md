---
version: alpha
name: 晨霧
description: 沒有框線、柔和陰影、湖水綠；跟著系統切換深淺
colors:
  light:
    background: "#e4ecee"
    surface: "#ffffff"
    on-surface: "#1c2b30"
    on-surface-variant: "#52666d"
    outline: "#a9bcc2"
    primary: "#0b6e78"
    on-primary: "#ffffff"
    error: "#b3372b"
    warning: "#9a5c00"
    haze: "#f3f8f8"
    chip: "#c3d6db"
  dark:
    background: "#10191c"
    surface: "#1b282c"
    on-surface: "#e3edef"
    on-surface-variant: "#a2b6bc"
    outline: "#53686f"
    primary: "#7fd3d8"
    on-primary: "#06262a"
    error: "#ff9d90"
    warning: "#e5ab55"
    haze: "#23383d"
    chip: "#3a525a"
typography:
  body:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 16px
    lineHeight: 1.75
  title:
    fontSize: 28px
    fontWeight: 600
    lineHeight: 1.35
  heading:
    fontSize: 18px
    fontWeight: 600
  question:
    fontSize: 18px
    fontWeight: 600
    lineHeight: 1.5
  label:
    fontSize: 15px
rounded:
  sm: 10px
  md: 10px
  lg: 18px
spacing:
  page-width: 760px
  card-gap: 20px
  card-padding: 24px
components:
  round-badge:
    backgroundColor: "{colors.haze}"
    textColor: "{colors.on-surface}"
    rounded: 9999px
  group-title:
    typography: "{typography.heading}"
    textColor: "{colors.on-surface-variant}"
    borderWidth: 0px
  card:
    borderWidth: 0px
    shadow: "0 6px 24px rgba(16, 50, 60, 0.14)"
  question:
    typography: "{typography.question}"
  button:
    backgroundColor: "{colors.chip}"
    borderWidth: 0px
  input:
    borderColor: "{colors.outline}"
  notice:
    backgroundColor: "{colors.haze}"
    textColor: "{colors.on-surface}"
---

# 晨霧

最安靜的一款：不畫框，靠淡淡的陰影和留白分開每一題，按鈕是淺灰藍色塊。深色模式是同一片湖面的夜晚。
