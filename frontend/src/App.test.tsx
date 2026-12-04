import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import App, { servicesByErrorRate } from './App';
import { PRODUCTION_API_ORIGIN, resolveApiBaseUrl } from './api';

const quality={raw_record_count:2,deduplicated_record_count:1,duplicate_records:[],service_name_variants:{},missing_latency_records:[],negative_cost_records:[],missing_daily_records:[],suspicious_records:[]};
const summary={requests:1000,errors:5,error_rate:.005,cost_usd:10,average_p95_ms:30,raw_record_count:2,deduplicated_record_count:1,daily:[{date:'2026-10-01',requests:1000,errors:5,error_rate:.005,average_p95_ms:30}],data_quality:quality,insights:[]};
const serviceRows={services:[{service:'auth-api',region:'ap-south-1',requests:1000,errors:5,error_rate:.005,cost_usd:10,average_p95_ms:30}]};
const respond=(url:string)=>({ok:true,headers:{get:()=> 'application/json'},json:()=>Promise.resolve(url.includes('/summary')?summary:url.includes('/services')?serviceRows:{records:[],count:0})});

describe('dashboard',()=>{
 afterEach(()=>{cleanup();vi.unstubAllGlobals()});
 it('loads dataset metrics and service rows from the API',async()=>{
  vi.stubGlobal('fetch',vi.fn((url:string)=>Promise.resolve(respond(url))));
  render(<App/>);
  await waitFor(()=>expect(screen.getAllByText('auth-api').length).toBeGreaterThan(0));
  expect(screen.getAllByText('1K').length).toBeGreaterThan(0);
  expect(screen.getByText('Infrastructure cost')).toBeTruthy();
 });
 it('applies service and name search filters to all dashboard requests',async()=>{
  const fetchMock=vi.fn((url:string)=>Promise.resolve(respond(url)));
  vi.stubGlobal('fetch',fetchMock);
  render(<App/>);
  await waitFor(()=>expect(screen.getAllByText('auth-api').length).toBeGreaterThan(0));
  fireEvent.change(screen.getByLabelText('Filter by service'),{target:{value:'auth-api'}});
  await waitFor(()=>expect(fetchMock.mock.calls.some(([url])=>url.includes('/summary?service=auth-api'))).toBe(true));
  fireEvent.change(screen.getByLabelText('Search services'),{target:{value:'auth'}});
  await waitFor(()=>expect(fetchMock.mock.calls.some(([url])=>url.includes('/summary?service=auth-api%26search=auth')||url.includes('/summary?service=auth-api&search=auth'))).toBe(true));
  expect(fetchMock.mock.calls.some(([url])=>url.includes('/services?service=auth-api&search=auth'))).toBe(true);
  expect(fetchMock.mock.calls.some(([url])=>url.includes('/usage?service=auth-api&search=auth'))).toBe(true);
  fireEvent.click(screen.getByText('Last 30 days'));
  fireEvent.change(screen.getByLabelText('Start date'),{target:{value:'2026-10-01'}});
  fireEvent.change(screen.getByLabelText('End date'),{target:{value:'2026-10-30'}});
  await waitFor(()=>expect(fetchMock.mock.calls.some(([url])=>url.includes('/summary?service=auth-api&start=2026-10-01&end=2026-10-30&search=auth'))).toBe(true));
  expect(fetchMock.mock.calls.some(([url])=>url.includes('/services?service=auth-api&start=2026-10-01&end=2026-10-30&search=auth'))).toBe(true);
  expect(fetchMock.mock.calls.some(([url])=>url.includes('/usage?service=auth-api&start=2026-10-01&end=2026-10-30&search=auth'))).toBe(true);
 });
 it('shows a useful error when an API endpoint returns HTML',async()=>{
  vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve({ok:true,headers:{get:()=> 'text/html'}})));
  render(<App/>);
  await waitFor(()=>expect(screen.getByText('Dashboard data unavailable')).toBeTruthy());
  expect(screen.getByText(/Check VITE_API_URL/)).toBeTruthy();
 });
 it('shows its loading state while API data is pending',()=>{
  vi.stubGlobal('fetch',vi.fn(()=>new Promise(()=>{})));
  render(<App/>);
  expect(screen.getByText('Connecting to operations data…')).toBeTruthy();
 });
 it('orders service comparison values by the actual error rate',()=>{
  const sorted=servicesByErrorRate([
   {service:'auth-api',region:'ap-south-1',requests:1000,errors:2,error_rate:.002,cost_usd:1,average_p95_ms:20},
   {service:'search',region:'ap-southeast-1',requests:1000,errors:12,error_rate:.012,cost_usd:2,average_p95_ms:30},
  ]);
  expect(sorted.map(service=>service.service)).toEqual(['search','auth-api']);
  expect(sorted.map(service=>service.error_rate_percent)).toEqual([1.2,.2]);
 });
 it('uses the production backend origin and retains the local Vite proxy path',()=>{
  expect(resolveApiBaseUrl({PROD:true})).toBe(`${PRODUCTION_API_ORIGIN}/api`);
  expect(resolveApiBaseUrl({PROD:true,VITE_API_URL:'https://api.example.test/'})).toBe('https://api.example.test/api');
  expect(resolveApiBaseUrl({PROD:true,VITE_API_URL:'https://api.example.test/api/'})).toBe('https://api.example.test/api');
  expect(resolveApiBaseUrl({PROD:false})).toBe('/api');
 });
});
