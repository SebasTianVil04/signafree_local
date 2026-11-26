import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
    stages: [
        { duration: '30s', target: 50 },
        { duration: '1m', target: 50 },
        { duration: '30s', target: 100 }, // Subimos a 100 para estresar un poco más
        { duration: '1m', target: 100 },
        { duration: '30s', target: 0 },
    ],
    thresholds: {
        http_req_duration: ['p(95)<800'],
        http_req_failed: ['rate<0.01'],
    },
};

const BASE_URL = 'http://signafree-local-backend-1:8001';

export default function () {
    // Endpoint público 1: Health
    let res = http.get(`${BASE_URL}/health`);
    check(res, { 'health 200': (r) => r.status === 200 });
    sleep(1);

    // Endpoint público 2: Raíz de la API
    res = http.get(`${BASE_URL}/`);
    check(res, { 'root 200': (r) => r.status === 200 });
    sleep(1);
}