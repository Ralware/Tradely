/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_SNAPSHOT_CACHE_MIB?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
