import { createRoot } from "react-dom/client";
import { LazyMotion, MotionConfig } from "motion/react";
import App from "./App";
import "./style.css";

// domMax (loaded lazily, motion-features.ts): layout animations (tab highlight, chat list reordering); reducedMotion "user" turns transform and layout animation off under prefers-reduced-motion
createRoot(document.getElementById("root")!).render(<MotionConfig reducedMotion="user"><LazyMotion features={() => import("./motion-features").then(r => r.default)} strict><App /></LazyMotion></MotionConfig>);
