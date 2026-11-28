/// <reference types="vite/client" />
interface ImportMetaEnv {
  readonly VITE_AUTH0_DOMAIN?: string;
  readonly VITE_AUTH0_CLIENT_ID?: string;
  readonly VITE_AUTH0_AUDIENCE?: string;
  readonly VITE_AUTH0_DATABASE_CONNECTION?: string;
  readonly VITE_AUTH0_GOOGLE_CONNECTION?: string;
}
