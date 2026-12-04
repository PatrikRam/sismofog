import http from 'k6/http';
import { check } from 'k6';

export const options = {
  stages: [
    { duration: '20s', target: 50 },
    { duration: '30s', target: 50 },
    { duration: '10s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1000'],
  },
};

export default function () {
  const id = `k6-${__VU}-${__ITER}-${Date.now()}`;
  const body = JSON.stringify({
    evento_id: id,
    nodo: 'k6',
    inicio: new Date().toISOString(),
    duracion_s: 1,
    celulares: ['A', 'B'],
    pga_max: 0.1,
    r_max: 3.5,
  });
  const r = http.post(`${__ENV.API_URL}/eventos`, body, {
    headers: {
      'Content-Type': 'application/json',
      'x-api-key': __ENV.API_KEY,
    },
  });
  check(r, { 'status 201': (x) => x.status === 201 });
}