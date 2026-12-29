import axios from 'axios';

/**
 * The doctor portal's own API client. A doctor's session is kept apart from the
 * team's (`doctor_token`, not `token`), so opening one never signs out the other.
 */
const KEY = 'doctor_token';
export const getDoctorToken = () => localStorage.getItem(KEY);
export const setDoctorToken = (t) => (t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY));

const API_BASE = process.env.REACT_APP_API_URL || 'http://localhost:8000/api/v1';
const api = axios.create({ baseURL: API_BASE, timeout: 60000 });

api.interceptors.request.use((config) => {
  const t = getDoctorToken();
  if (t) config.headers.Authorization = `Bearer ${t}`;
  return config;
});
api.interceptors.response.use((r) => r, (error) => {
  if (error.response?.status === 401) {
    setDoctorToken(null);
    window.location.replace('/login');
  }
  return Promise.reject(error);
});

export const getDoctor = () => api.get('/doctor/me');
export const updateDoctor = (data) => api.put('/doctor/me', data);
export const changeDoctorPassword = (data) => api.post('/doctor/change-password', data);
export const getDoctorBoards = () => api.get('/doctor/boards');
export const getDoctorMessages = () => api.get('/doctor/communications');
// Poll buttons inside the message point at the API's public address.
export const getDoctorMessage = (id) =>
  api.get(`/doctor/communications/${id}`, { params: { api_base: new URL(API_BASE, window.location.origin).href } });
export const getDoctorConferences = () => api.get('/doctor/conferences');
export const getDoctorProjects = () => api.get('/doctor/projects');
export const doctorFileUrl = (path) => `${API_BASE}${path}`;
export const forgotDoctorPassword = (email) => api.post('/public/doctor/forgot-password', { email });
export const resetDoctorPassword = (token, password) =>
  api.post('/public/doctor/reset-password', { token, new_password: password });
