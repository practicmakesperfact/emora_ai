// ============================================================
// Emora AI — Language Context (English Only)
// Language switching removed - system now only supports English
// ============================================================

'use client';

import React, {
  createContext,
  useContext,
  type ReactNode,
} from 'react';

export type AppLanguage = 'en';

interface LanguageContextValue {
  lang: AppLanguage;
  setLang: (l: AppLanguage) => void;
  t: (en: string, am?: string) => string;
}

const LanguageContext = createContext<LanguageContextValue>({
  lang: 'en',
  setLang: () => {},
  t: (en) => en,
});

export function LanguageProvider({ children }: { children: ReactNode }) {
  // Always English
  const lang: AppLanguage = 'en';
  
  const setLang = () => {
    // No-op: language switching disabled
  };

  /** Always returns English text (first parameter) */
  const t = (en: string, _am?: string) => en;

  return (
    <LanguageContext.Provider value={{ lang, setLang, t }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}
