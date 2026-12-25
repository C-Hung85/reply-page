---
version: alpha
name: 植物標本館
description: 米白台紙、細線、黑體字、寬字距標題，深苔綠只用在選定的地方
colors:
  background: "#e9e6d8"
  surface: "#fbf9f0"
  on-surface: "#262a22"
  on-surface-variant: "#565c4c"
  outline: "#8b8f78"
  primary: "#2f5a3a"
  on-primary: "#fbf9f0"
  error: "#9c2f22"
  warning: "#a5650f"
  label: "#f1e7bf"
typography:
  body:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 17px
    lineHeight: 1.75
  title:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: 1.5px
  heading:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 20px
    fontWeight: 700
    letterSpacing: 2px
  question:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 20px
    fontWeight: 700
    lineHeight: 1.5
  label:
    fontFamily: "Noto Sans TC, sans-serif"
    fontSize: 15px
rounded:
  sm: 0px
  md: 0px
  lg: 0px
spacing:
  page-width: 720px
  card-gap: 28px
  card-padding: 24px
components:
  round-badge:
    backgroundColor: "{colors.label}"
    textColor: "{colors.on-surface}"
    borderColor: "{colors.primary}"
    borderWidth: 3px
    borderStyle: double
    rounded: 0px
  group-title:
    typography: "{typography.heading}"
    borderColor: "{colors.primary}"
    borderWidth: 3px
    borderStyle: double
  card:
    borderWidth: 1px
    shadow: "0 1px 0 {colors.outline}"
  question:
    typography: "{typography.question}"
  notice:
    backgroundColor: "{colors.label}"
    textColor: "{colors.on-surface}"
    borderColor: "{colors.outline}"
    borderWidth: 1px
---

# 植物標本館

像抽屜裡的標本台紙：米白底、細線、貼著淡黃標籤。留白多，全部用黑體，每台裝置看起來都一樣；標題拉開字距，標籤加雙線框，味道來自紙色和線條，不靠字體。苔綠只留給選定的答案。
