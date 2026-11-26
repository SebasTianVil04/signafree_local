import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

@Injectable({ providedIn: 'root' })
export class DeletreoService {
  private apiUrl = `${environment.apiUrl}/reconocimiento-video`;

  constructor(private http: HttpClient) {}

  reconocerDeletreo(sessionId: string, frames: any[], categoriaId?: number): Observable<any> {
    return this.http.post(`${this.apiUrl}/secuencia-deletreo`, {
      session_id: sessionId,
      frames: frames,
      categoria_id: categoriaId,
    });
  }

  resetDeletreo(sessionId: string): Observable<any> {
    return this.http.post(`${this.apiUrl}/deletreo/reset`, { session_id: sessionId });
  }
}