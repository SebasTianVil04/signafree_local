import { TestBed } from '@angular/core/testing';

import { CopiasEstadoService } from './copias-estado.service';

describe('CopiasEstadoService', () => {
  let service: CopiasEstadoService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(CopiasEstadoService);
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });
});
