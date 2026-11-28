import { createRoot } from "react-dom/client";
import { LazyMotion, MotionConfig, domMax } from "motion/react";
import App from "./App";
import "./style.css";

// domMax: layout animations (tab highlight, chat list reordering); reducedMotion "user" turns transform and layout animation off under prefers-reduced-motion
createRoot(document.getElementById("root")!).render(<MotionConfig reducedMotion="user"><LazyMotion features={domMax} strict><App /></LazyMotion></MotionConfig>);
