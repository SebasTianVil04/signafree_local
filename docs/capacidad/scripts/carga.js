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

const BASE_URL = 'http://signafree-local-web-1:80';

export default function () {

    let res = http.get(`${BASE_URL}/`);
    check(res, { 'status es 200': (r) => r.status === 200 });
    sleep(2);


    res = http.get(`${BASE_URL}/api/v1/lecciones`);
    check(res, { 'API lecciones 200': (r) => r.status === 200 });
    sleep(1);
}