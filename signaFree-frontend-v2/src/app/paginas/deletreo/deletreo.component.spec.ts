import { ComponentFixture, TestBed } from '@angular/core/testing';

import { DeletreoComponent } from './deletreo.component';

describe('DeletreoComponent', () => {
  let component: DeletreoComponent;
  let fixture: ComponentFixture<DeletreoComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DeletreoComponent]
    })
    .compileComponents();

    fixture = TestBed.createComponent(DeletreoComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
