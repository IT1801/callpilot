import { DARK_SCHEME_QUERY, THEME_STORAGE_KEY } from "./theme";

export const THEME_INIT_SCRIPT = `(function(){try{var stored=localStorage.getItem(${JSON.stringify(THEME_STORAGE_KEY)});var isDark=stored==="dark"||(stored!=="light"&&matchMedia(${JSON.stringify(DARK_SCHEME_QUERY)}).matches);var root=document.documentElement;root.classList.toggle("dark",isDark);root.style.colorScheme=isDark?"dark":"light";}catch(e){}})();`;
