import {defineConfig} from 'vite';

// The browser calls /api on the React origin; Vite forwards it to Python.
// Set VIZINTEL_API_TARGET to change the upstream without rebuilding React.
export default defineConfig({server:{
  host:'127.0.0.1', port:5173, strictPort:true,
  proxy:{'/api':{target:process.env.VIZINTEL_API_TARGET||'http://127.0.0.1:8004',changeOrigin:false}},
}});
