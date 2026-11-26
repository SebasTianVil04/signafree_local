import { TestBed } from '@angular/core/testing';

import { DeletreoService } from './deletreo.service';

describe('DeletreoService', () => {
  let service: DeletreoService;

  beforeEach(() => {
    TestBed.configureTestingModule({});
    service = TestBed.inject(DeletreoService);
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });
});
