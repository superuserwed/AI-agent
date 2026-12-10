"use client";
import Link from "next/link";
import { useState } from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";

export function StudioHeader() {
  const { setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  return (
    <header
      className="studio-head floating-menu"
      onMouseLeave={() => setOpen(false)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") setOpen(false);
      }}
    >
      <Link className="home-link" href="/" onFocus={() => setOpen(false)} onMouseEnter={() => setOpen(false)}>AI投研</Link>
      <nav aria-label="站点导航" onMouseEnter={() => setOpen(true)}>
        {["关于产品", "联系我们", "个人中心"].map((title) => (
          <button
            key={title}
            aria-expanded={open}
            aria-controls="header-panel"
            onFocus={() => setOpen(true)}
            onClick={() => setOpen(true)}
          >
            {title}
          </button>
        ))}
      </nav>
      <button
        className="theme-switch" aria-label="切换深浅主题" title="切换深浅主题"
        onFocus={() => setOpen(false)} onMouseEnter={() => setOpen(false)}
        onClick={() =>
          setTheme(
            document.documentElement.classList.contains("dark")
              ? "light"
              : "dark"
          )
        }
      >
        <Sun className="sun" size={15} />
        <Moon className="moon" size={15} />
      </button>
      {open && (
        <div id="header-panel" className="menu-columns">
          <div>
            <p>研序 · 个股研究工作台</p>
            <Link href="/">产品首页</Link>
          </div>
          <div>
            <p>FIN6127 项目组</p>
            <p>联系渠道待公布</p>
          </div>
          <div>
            <p>本地演示访客</p>

          </div>
        </div>
      )}
    </header>
  );
}
