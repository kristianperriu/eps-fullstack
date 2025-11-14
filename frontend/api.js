// src/api.js
import axios from 'axios';

const computeApiBase = () => {
	const envBase = (import.meta.env.VITE_API_BASE_URL || '').trim()
	if (envBase) {
		return envBase.replace(/\/$/, '')
	}
	if (typeof window !== 'undefined' && window.location) {
		const origin = window.location.origin.replace(/\/$/, '')
		return `${origin}/api`
	}
	return '/api'
}

const API_URL = computeApiBase()

// Authentication
export const login = (credentials) => axios.post(`${API_URL}/auth/jwt/login`, credentials);
export const signup = (data) => axios.post(`${API_URL}/auth/register`, data);

// Profile
export const getProfile = () => axios.get(`${API_URL}/profile/me`);
export const updateProfile = (update) => axios.patch(`${API_URL}/profile/me`, update);

// Model control
export const setParams = (params) => axios.post(`${API_URL}/models/interact/set_params`, null, { params });
export const trainModel = () => axios.post(`${API_URL}/models/interact/train`);
export const getDelEffData = () => axios.get(`${API_URL}/models/interact/del-eff-data`);
export const deleteClick = (payload) => axios.post(`${API_URL}/models/interact/delete-click`, payload);
export const resetModel = (reuseParams=true) => axios.post(`${API_URL}/models/interact/reset`, null, { params: { reuse_params: reuseParams } });
