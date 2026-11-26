import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
    stages: [
        { duration: '30s', target: 25 },
        { duration: '1m', target: 25 },
        { duration: '30s', target: 50 },
        { duration: '1m', target: 50 },
        { duration: '30s', target: 0 },
    ],
    thresholds: {
        http_req_duration: ['p(95)<800'],
        http_req_failed: ['rate<0.01'],
    },
};

// Apuntamos directo al backend por dentro de Docker
const BASE_URL = 'http://signafree-local-backend-1:8001';

export default function () {
    // 1. Probar el endpoint de salud (no requiere CSRF)
    let res = http.get(`${BASE_URL}/health`);
    check(res, { 'health 200': (r) => r.status === 200 });
    sleep(1);

    // 2. Probar un endpoint de la API (Ejemplo: /api/v1/roles/permisos)
    // Si este también falla por CSRF, lo quitamos, pero probémoslo.
    res = http.get(`${BASE_URL}/api/v1/roles/permisos`);
    check(res, { 'API 200': (r) => r.status === 200 });
    sleep(1);
}