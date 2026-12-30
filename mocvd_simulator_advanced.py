"""
Advanced MOCVD Reactor Simulator
- 3D Wafer Temperature Mapping
- Multiple Precursor Tracking
- Real-time Interactive GUI
"""

import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
from scipy.integrate import odeint
import tkinter as tk
from tkinter import Scale, Button, Label, Frame
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import threading


class AdvancedMOCVDReactor:
    """Advanced MOCVD reactor with multiple precursors and spatial temperature"""

    def __init__(self, T_ambient=298, chamber_volume=0.01, total_flow=100):
        self.T_ambient = T_ambient
        self.chamber_volume = chamber_volume
        self.total_flow = total_flow

        # Precursor properties: [name, fraction, Ea (J/mol), A (1/s)]
        self.precursors = {
            'TMGa': {'fraction': 0.05, 'Ea': 75000, 'A': 1e10, 'density': 5300},
            'TMAl': {'fraction': 0.03, 'Ea': 85000, 'A': 5e9, 'density': 2700},
            'AsH3': {'fraction': 0.02, 'Ea': 70000, 'A': 2e10, 'density': 5320}
        }

        self.R = 8.314
        self.wafer_size = 50  # mm

    def growth_rate_precursor(self, T, P, precursor_name):
        """Growth rate for individual precursor"""
        if T < 450:
            return 0.01

        props = self.precursors[precursor_name]
        k = props['A'] * np.exp(-props['Ea'] / (self.R * T))
        growth = k * P * props['fraction'] * 100

        if T > 723:
            growth = min(growth, 100)

        return growth

    def temperature_profile(self, T_center, wafer_pos_x, wafer_pos_y):
        """
        Calculate temperature at position on wafer
        Gaussian profile from center with edge cooling
        """
        distance = np.sqrt(wafer_pos_x**2 + wafer_pos_y**2)
        sigma = self.wafer_size / 4

        # Gaussian decay from center
        temp_variation = T_center * np.exp(-(distance**2) / (2 * sigma**2))

        # Add slight edge cooling
        edge_effect = np.clip(1 - (distance / self.wafer_size) * 0.1, 0.85, 1.0)

        return temp_variation * edge_effect

    def derivatives(self, state, t, T_setpoint, precursor_fractions):
        """
        ODE derivatives
        State: [T_center, P, thickness_TMGa, thickness_TMAl, thickness_AsH3]
        """
        T_center, P, thick_tmga, thick_tmal, thick_ash3 = state

        # Temperature control
        tau_T = 100
        dT_dt = (T_setpoint - T_center) / tau_T if T_center < T_setpoint else -0.5

        # Pressure dynamics
        P_target = 5000
        tau_P = 200
        dP_dt = (P_target - P) / tau_P

        # Individual precursor growth rates
        k_tmga = self.growth_rate_precursor(T_center, P / 101325, 'TMGa')
        k_tmal = self.growth_rate_precursor(T_center, P / 101325, 'TMAl')
        k_ash3 = self.growth_rate_precursor(T_center, P / 101325, 'AsH3')

        # Convert nm/min to m/s
        dthick_tmga_dt = k_tmga * 1e-9 / 60
        dthick_tmal_dt = k_tmal * 1e-9 / 60
        dthick_ash3_dt = k_ash3 * 1e-9 / 60

        return [dT_dt, dP_dt, dthick_tmga_dt, dthick_tmal_dt, dthick_ash3_dt]

    def run_simulation(self, t_end=3600, T_setpoint=623):
        """Run transient simulation"""
        t = np.linspace(0, t_end, 200)
        state0 = [self.T_ambient, 101325, 0, 0, 0]

        solution = odeint(lambda s, time: self.derivatives(
            s, time, T_setpoint, self.precursors),
            state0, t)

        return t, solution

    def generate_wafer_map(self, T_center, grid_size=20):
        """Generate 3D temperature map across wafer"""
        x = np.linspace(-self.wafer_size/2, self.wafer_size/2, grid_size)
        y = np.linspace(-self.wafer_size/2, self.wafer_size/2, grid_size)
        X, Y = np.meshgrid(x, y)

        Z = np.zeros_like(X)
        for i in range(grid_size):
            for j in range(grid_size):
                Z[i, j] = self.temperature_profile(T_center, X[i, j], Y[i, j])

        return X, Y, Z

    def plot_advanced_results(self, t, solution):
        """Create comprehensive visualization"""
        fig = plt.figure(figsize=(16, 12))

        # Extract solution components
        T = solution[:, 0] - 273.15
        P = solution[:, 1] / 133.322
        thick_tmga = solution[:, 2] * 1e6
        thick_tmal = solution[:, 3] * 1e6
        thick_ash3 = solution[:, 4] * 1e6

        # Plot 1: Temperature
        ax1 = fig.add_subplot(3, 3, 1)
        ax1.plot(t/60, T, 'r-', linewidth=2.5)
        ax1.set_ylabel('Temp (C)', fontsize=10)
        ax1.set_title('Chamber Temperature', fontweight='bold')
        ax1.grid(True, alpha=0.3)

        # Plot 2: Pressure
        ax2 = fig.add_subplot(3, 3, 2)
        ax2.plot(t/60, P, 'b-', linewidth=2.5)
        ax2.set_ylabel('Pressure (Torr)', fontsize=10)
        ax2.set_title('Chamber Pressure', fontweight='bold')
        ax2.grid(True, alpha=0.3)

        # Plot 3: Individual Precursor Thickness
        ax3 = fig.add_subplot(3, 3, 3)
        ax3.plot(t/60, thick_tmga, 'g-', linewidth=2.5, label='TMGa')
        ax3.plot(t/60, thick_tmal, 'purple', linewidth=2.5, label='TMAl')
        ax3.plot(t/60, thick_ash3, 'orange', linewidth=2.5, label='AsH3')
        ax3.set_ylabel('Thickness (um)', fontsize=10)
        ax3.set_title('Individual Precursor Growth', fontweight='bold')
        ax3.legend(fontsize=8)
        ax3.grid(True, alpha=0.3)

        # Plot 4: Total Film Thickness
        ax4 = fig.add_subplot(3, 3, 4)
        total_thick = thick_tmga + thick_tmal + thick_ash3
        ax4.plot(t/60, total_thick, 'k-', linewidth=2.5)
        ax4.fill_between(t/60, total_thick, alpha=0.3)
        ax4.set_xlabel('Time (min)', fontsize=10)
        ax4.set_ylabel('Total Thickness (um)', fontsize=10)
        ax4.set_title('Total Deposited Film', fontweight='bold')
        ax4.grid(True, alpha=0.3)

        # Plot 5: Growth Rate (All Precursors)
        ax5 = fig.add_subplot(3, 3, 5)
        growth_tmga = np.gradient(thick_tmga, t/60)
        growth_tmal = np.gradient(thick_tmal, t/60)
        growth_ash3 = np.gradient(thick_ash3, t/60)
        ax5.plot(T, growth_tmga, 'g-', marker='o', markersize=3, label='TMGa')
        ax5.plot(T, growth_tmal, 'purple', marker='s', markersize=3, label='TMAl')
        ax5.plot(T, growth_ash3, 'orange', marker='^', markersize=3, label='AsH3')
        ax5.set_xlabel('Temperature (C)', fontsize=10)
        ax5.set_ylabel('Growth Rate (um/min)', fontsize=10)
        ax5.set_title('Growth Rate vs Temperature', fontweight='bold')
        ax5.legend(fontsize=8)
        ax5.grid(True, alpha=0.3)

        # Plot 6: Composition Evolution (stacked)
        ax6 = fig.add_subplot(3, 3, 6)
        ax6.stackplot(t/60, thick_tmga, thick_tmal, thick_ash3,
                     labels=['TMGa', 'TMAl', 'AsH3'], alpha=0.7)
        ax6.set_xlabel('Time (min)', fontsize=10)
        ax6.set_ylabel('Thickness (um)', fontsize=10)
        ax6.set_title('Film Composition', fontweight='bold')
        ax6.legend(fontsize=8, loc='upper left')
        ax6.grid(True, alpha=0.3)

        # Plot 7: 3D Wafer Temperature Map
        ax7 = fig.add_subplot(3, 3, 7, projection='3d')
        X, Y, Z = self.generate_wafer_map(T[-1] + 273.15, grid_size=15)
        surf = ax7.plot_surface(X, Y, Z, cmap='hot', alpha=0.8)
        ax7.set_xlabel('X (mm)', fontsize=9)
        ax7.set_ylabel('Y (mm)', fontsize=9)
        ax7.set_zlabel('Temp (K)', fontsize=9)
        ax7.set_title('Wafer Temperature Map', fontweight='bold', fontsize=10)
        fig.colorbar(surf, ax=ax7, pad=0.1, shrink=0.8)

        # Plot 8: Temperature Contour Map
        ax8 = fig.add_subplot(3, 3, 8)
        X, Y, Z = self.generate_wafer_map(T[-1] + 273.15, grid_size=20)
        contour = ax8.contourf(X, Y, Z, levels=15, cmap='hot')
        ax8.set_xlabel('X (mm)', fontsize=10)
        ax8.set_ylabel('Y (mm)', fontsize=10)
        ax8.set_title('Temperature Contour', fontweight='bold')
        fig.colorbar(contour, ax=ax8)

        # Plot 9: Precursor Efficiency
        ax9 = fig.add_subplot(3, 3, 9)
        total_growth = total_thick[-1]
        efficiency = [thick_tmga[-1]/total_growth*100,
                     thick_tmal[-1]/total_growth*100,
                     thick_ash3[-1]/total_growth*100]
        colors = ['green', 'purple', 'orange']
        ax9.pie(efficiency, labels=['TMGa', 'TMAl', 'AsH3'],
               autopct='%1.1f%%', colors=colors, startangle=90)
        ax9.set_title('Deposition Efficiency', fontweight='bold')

        plt.tight_layout()
        return fig


# Standalone simulation function for GUI
def run_sim_thread(reactor, T_setpoint, result_container):
    """Run simulation in background thread"""
    t, solution = reactor.run_simulation(t_end=3600, T_setpoint=T_setpoint)
    result_container['t'] = t
    result_container['solution'] = solution
    result_container['done'] = True


if __name__ == "__main__":
    print("Advanced MOCVD Reactor Simulator")
    print("="*50)

    reactor = AdvancedMOCVDReactor(T_ambient=25, total_flow=100)

    print("Running advanced simulation...")
    t, solution = reactor.run_simulation(t_end=3600, T_setpoint=623)

    # Extract results
    T = solution[:, 0] - 273.15
    P = solution[:, 1] / 133.322
    thick_tmga = solution[:, 2] * 1e6
    thick_tmal = solution[:, 3] * 1e6
    thick_ash3 = solution[:, 4] * 1e6
    total_thick = thick_tmga + thick_tmal + thick_ash3

    print("\n" + "="*55)
    print("ADVANCED MOCVD RESULTS")
    print("="*55)
    print(f"Final Temperature:    {T[-1]:.1f} C")
    print(f"Final Pressure:       {P[-1]:.2f} Torr")
    print(f"\nDeposited Layers:")
    print(f"  TMGa (Ga):          {thick_tmga[-1]:.3f} um")
    print(f"  TMAl (Al):          {thick_tmal[-1]:.3f} um")
    print(f"  AsH3 (As):          {thick_ash3[-1]:.3f} um")
    print(f"  Total Film:         {total_thick[-1]:.3f} um")
    print(f"\nAverage Growth Rate:  {total_thick[-1]/(t[-1]/60):.4f} um/min")
    print("="*55)

    print("\nGenerating comprehensive plots...")
    fig = reactor.plot_advanced_results(t, solution)
    plt.savefig('mocvd_advanced_results.png', dpi=150, bbox_inches='tight')
    print("[OK] Saved: mocvd_advanced_results.png")
    plt.close()

    print("Simulation complete!")
